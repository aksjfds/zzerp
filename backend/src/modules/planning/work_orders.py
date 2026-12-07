"""Department work orders are derived assignments, without execution state."""

from domain.production_operations import WORKSHOP_ASSIGNMENT_OPERATIONS, allows_department_filter, selected_operations
from query_filters import search_term, time_ordering
from sqlalchemy import delete, func, select

from database import SessionLocal
from modules.customer_orders.order_api import order_source_records
from modules.engineering.product_reference_api import ensure_selectable_version
from modules.errors import DomainError
from modules.organization.read_api import (
    allows_manual_issue,
    allows_receipts,
    operation_names,
    is_warehouse,
    requires_inspection,
    uses_assembly_tree,
)
from modules.planning.current_records import select_current
from modules.planning.workshop_assignments import order_assignments
from modules.planning.material_movements import (
    ensure_plan_without_movements,
    movement_totals,
)
from modules.planning.material_search import filter_dates, matching_material_orders
from modules.planning.persistence import (
    DepartmentWorkOrder,
    DepartmentWorkOrderMovement,
    ProductionPlan,
    ProductionPlanItem,
    QcReceipt,
)
from modules.planning.plan_design import (
    create_plan_routes,
    item_key,
    material_number,
    order_department_filter,
    order_product_filter,
    order_scope_filter,
    plan_items,
    plan_material_context,
    route_key,
    route_references,
    with_plan_design,
)
from modules.planning.quality_totals import inspection_totals
from modules.planning.warehouse_stock import warehouse_dispatched
from modules.sales.customer_api import customer_names_by_ids


def rebuild_work_orders(session, plan: ProductionPlan) -> None:
    ensure_plan_without_movements(session, plan.id)
    quantities = []
    items = list(session.scalars(with_plan_design(select(ProductionPlanItem)
        .where(ProductionPlanItem.production_plan_id == plan.id).order_by(ProductionPlanItem.product_id))))
    if not items:
        raise DomainError("plan_products_required", "生产计划至少需要一个产品")
    for item in items:
        ensure_selectable_version(item.design_version)
        create_plan_routes(session, item)
    session.flush()
    routes_by_item = {}
    for route in route_references(session, item_keys={item_key(item) for item in items}).values():
        routes_by_item.setdefault(route.plan_item_id, []).append(route)
    for item in items:
        if item.plan_item_id not in routes_by_item:
            raise DomainError("plan_product_routes_missing", "计划产品缺少执行路线，不能确认计划", status_code=409)
        part_quantities = {part['part_node_id']: part['plan_quantity'] for part in item.preparation_parts}
        for route in routes_by_item[item.plan_item_id]:
            if part_quantities:
                quantity = part_quantities.get(route.material_node_id, 0)
            else:
                quantity = item.plan_quantity if route.department_code == 'finished' else item.plan_quantity * route.unit_requirement
            if not 0 < quantity <= 2147483647:
                raise DomainError("department_plan_quantity_invalid", "部门计划数超出允许范围")
            quantities.append((item.plan_item_id, item.product_id, route.material_node_id, route.department_node_id, quantity))
    session.execute(delete(DepartmentWorkOrder).where(
        DepartmentWorkOrder.production_plan_id == plan.id))
    for plan_item_id, product_id, material_id, department_id, quantity in quantities:
        session.add(DepartmentWorkOrder(
            production_plan_id=plan.id, plan_item_id=plan_item_id, product_id=product_id,
            material_node_id=material_id, department_node_id=department_id, plan_quantity=quantity,
        ))
    session.flush()


def component_upstream_names(context, target):
    upstream = {}
    for source, targets in sorted(context['routes'].successors.items()):
        if target not in targets:
            continue
        label = context['department_labels'][source[1]]
        for part in context['requirements'][source[0]]:
            names = upstream.setdefault(part, [])
            if label not in names:
                names.append(label)
    return upstream


def assembly_components(session, orders, routes, contexts):
    candidates = [order for order in orders if uses_assembly_tree(
        routes[route_key(order)].department_code)]
    assemblies = [order for order in candidates
                  if len(contexts[item_key(order)]["requirements"][order.material_node_id]) > 1]
    if not assemblies:
        return {}
    received = {(order_id, material): int(quantity) for order_id, material, quantity in session.execute(
        select_current(DepartmentWorkOrderMovement.work_order_id, DepartmentWorkOrderMovement.input_material_node_id,
               func.sum(DepartmentWorkOrderMovement.quantity))
        .where(DepartmentWorkOrderMovement.work_order_id.in_({order.id for order in assemblies}),
               DepartmentWorkOrderMovement.direction == "receipt")
        .group_by(DepartmentWorkOrderMovement.work_order_id, DepartmentWorkOrderMovement.input_material_node_id))}
    result = {}
    for order in assemblies:
        context = contexts[item_key(order)]
        requirements = context["requirements"][order.material_node_id]
        upstream = component_upstream_names(context, (order.material_node_id, order.department_node_id))
        result[order.id] = [dict(material_node_id=part, **context["parts"][part],
            upstream_departments=upstream.get(part, []),
            required_quantity=str(order.plan_quantity * requirements[part]),
            received_quantity=str(received.get((order.id, part), 0)))
            for part in sorted(requirements, key=lambda part: context["parts"][part]["part_no"])]
    return result


def list_work_orders(
    page: int, page_size: int, *, department_scope: str | None, department_code: str | None = None,
    plan_id: int | None = None, work_order_id: int | None = None, plan_no: str | None = None,
    product_keyword: str | None = None, date_from=None, date_to=None,
    table_filters=None,
) -> tuple[list[dict], int]:
    if not allows_department_filter(department_scope, department_code):
        raise DomainError('department_access_denied', '只能查看本部门工序任务', status_code=403)
    department_code = department_code or department_scope
    with SessionLocal() as session:
        departments = operation_names(session)
        if department_code is not None and not set(selected_operations(department_code)).intersection(departments):
            raise DomainError("department_not_found", "生产部门不存在", status_code=404)
        conditions = [ProductionPlan.status != "draft", ProductionPlan.confirmed_at.is_not(None)]
        if work_order_id is None:
            conditions.append(~order_department_filter("warehouse"))
        if work_order_id is not None:
            conditions.append(DepartmentWorkOrder.id == work_order_id)
        if department_code is not None:
            conditions.append(order_scope_filter(department_code, authorization_scope=department_scope))
        if search_term(table_filters):
            conditions.append(DepartmentWorkOrder.id.in_(matching_material_orders(search=search_term(table_filters))))
        if plan_id is not None:
            conditions.append(ProductionPlan.id == plan_id)
        if plan_no:
            conditions.append(ProductionPlan.plan_no.ilike(f"%{plan_no.strip()}%"))
        if product_keyword:
            conditions.append(order_product_filter(product_keyword))
        statement = (
            select_current(DepartmentWorkOrder, ProductionPlan)
            .join(ProductionPlan, ProductionPlan.id == DepartmentWorkOrder.production_plan_id)
            .where(*conditions)
        )
        statement = filter_dates(statement, DepartmentWorkOrder.scheduled_date, date_from, date_to)
        total = session.scalar(select_current(func.count()).select_from(statement.subquery())) or 0
        rows = session.execute(
            statement.order_by(*time_ordering(table_filters, {'scheduled_date': DepartmentWorkOrder.scheduled_date}, (DepartmentWorkOrder.id.desc(),)))
            .offset((page - 1) * page_size).limit(page_size)
        ).all()
        return serialize_work_orders(session, rows, departments=departments, department_scope=department_scope), total


def route_neighbor_names(context):
    successors = context['routes'].successors
    predecessors = {key: set() for key in successors}
    for source, targets in successors.items():
        for target in targets:
            predecessors[target].add(source)
    labels = context['department_labels']
    return {key: {
        'upstream_departments': list(dict.fromkeys(labels[node_id] for _, node_id in sorted(predecessors[key]))),
        'downstream_departments': list(dict.fromkeys(labels[node_id] for _, node_id in sorted(targets))),
    } for key, targets in successors.items()}


def serialize_work_orders(session, rows, *, include_components=True, include_assignments=True, departments=None,
                          items=None, contexts=None, department_scope=None):
    if not rows:
        return []
    routes = route_references(session, route_keys={route_key(order) for order, plan in rows})
    if items is None:
        items = plan_items(session, {item_key(order) for order, plan in rows}, with_design=contexts is None)
    customers = customer_names_by_ids(session, {plan.customer_id for order, plan in rows})
    if departments is None:
        departments = operation_names(session)
    if any(route_key(order) not in routes for order, plan in rows):
        raise DomainError("department_work_order_route_missing", "部门工单关联的计划执行路线不存在，请检查计划资料", status_code=409)
    orders = [order for order, plan in rows]
    if contexts is None:
        contexts = {key: plan_material_context(item) for key, item in items.items()}
    neighbors = {key: route_neighbor_names(context) for key, context in contexts.items()}
    components = assembly_components(session, orders, routes, contexts) if include_components else {}
    totals = movement_totals(session, orders, contexts)
    qc_received = dict(session.execute(select_current(QcReceipt.work_order_id, func.sum(QcReceipt.quantity)).where(QcReceipt.work_order_id.in_({o.id for o in orders})).group_by(QcReceipt.work_order_id)).all())
    quality = inspection_totals(session, {order.id for order in orders if requires_inspection(routes[route_key(order)].department_code)})
    dispatched = warehouse_dispatched(session, {order.id for order in orders if is_warehouse(routes[route_key(order)].department_code)})
    assignments = order_assignments(session, {order.id for order in orders
        if routes[route_key(order)].department_code in WORKSHOP_ASSIGNMENT_OPERATIONS}, department_scope) if include_assignments else {}
    order_sources = order_source_records(session, {plan.customer_order_id for order, plan in rows if plan.customer_order_id is not None})
    data = []
    for order, plan in rows:
        route = routes[route_key(order)]
        item = items[item_key(order)]
        product = item
        good, scrap, rework, lost = quality.get(order.id, (0, 0, 0, 0))
        data.append({
            "assignments": assignments.get(order.id, []),
            **neighbors[item_key(order)][(order.material_node_id, order.department_node_id)],
            "id": order.id, "production_plan_id": plan.id, "plan_item_id": order.plan_item_id, "material_node_id": order.material_node_id, "department_node_id": order.department_node_id,
            "plan_no": plan.plan_no, "customer_name": customers.get(plan.customer_id, '跨客户备料'),
            "preparation_type": ('parts' if item.preparation_parts else 'finished') if plan.kind == 'stock' else None,
            "order_quantity": order_sources[plan.customer_order_id]['quantities'].get(item.customer_order_item_id) if plan.kind == 'order' else None,
            "product_id": order.product_id, "factory_code": product.factory_code,
            "version_value": item.version_value, "product_name": product.product_name, "part_no": item.factory_code if route.department_code == 'finished' else material_number(contexts[item_key(order)], order.material_node_id),
            "part_name": '成品' if route.department_code == 'finished' else route.part_name, "department_code": route.department_code,
            "department_name": contexts[item_key(order)]["department_labels"].get(order.department_node_id, departments[route.department_code]),
            "execution_target_code": route.execution_target_code,
            "department_occurrence": contexts[item_key(order)]['department_occurrences'][(order.material_node_id, order.department_node_id)],
            "can_receive": allows_receipts(route.department_code),
            "supports_workshop_assignment": route.department_code in WORKSHOP_ASSIGNMENT_OPERATIONS,
            "can_issue": order.plan_quantity > 0 and allows_manual_issue(route.department_code) and route.department_code != 'purchase',
            "requires_inspection": requires_inspection(route.department_code),
            "lost_quantity": str(lost), "good_quantity": str(good), "scrap_quantity": str(scrap), "rework_quantity": str(rework),
            "plan_quantity": order.plan_quantity, "plan_status": plan.status,
            "is_frozen": item.freeze_note is not None,
            "scheduled_date": order.scheduled_date.isoformat() if order.scheduled_date else None,
            "schedule_revision": order.schedule_revision,
            "received_quantity": str(qc_received.get(order.id, 0)) if requires_inspection(route.department_code) else totals.get(order.id, ("0", "0"))[0],
            "issued_quantity": str(int(totals.get(order.id, ("0", "0"))[1]) + dispatched.get(order.id, 0)),
            "components": components.get(order.id, []),
        })
    return data
