"""Read referenced engineering designs and project executable plan routes."""

from domain.handoff_routes import department_occurrences, resolve_handoff_routes
from domain.material_numbers import compact_part_numbers
from domain.outsourcing import validate_outsource_processes
from domain.process_flow import material_routes
from domain.production_operations import flow_operation_name, selected_operations
from domain.production_scope import execution_scope
from domain.route_order import department_route_order
from schemas.engineering import ProcessFlowPayload
from sqlalchemy import select, tuple_
from sqlalchemy.orm import aliased, joinedload

from modules.customer_orders.order_api import require_plan_source
from modules.engineering.model_api import ProductVersion
from modules.engineering.product_reference_api import (
    get_product_references,
    lock_product_rows,
    product_design_values,
    read_product_design,
)
from modules.errors import DomainError
from modules.organization.read_api import resolve_execution_targets, validate_operations
from modules.planning.material_search import matching_material_orders
from modules.planning.persistence import (
    DepartmentWorkOrder,
    PlanProductRoute,
    ProductionPlanItem,
)
from modules.planning.preparation import preparation_flow


def prepare_plan_references(session, payload, plan=None):
    if any(item.preparation_parts for item in payload.items):
        validate_operations(session, {'qc', 'warehouse'})
    customer_id = None
    product_ids = {item.product_id for item in payload.items}
    if payload.kind == 'order':
        customer_id = require_plan_source(session, payload.customer_order_id,
            {item.customer_order_item_id for item in payload.items}, allow_closed=plan is not None)
    existing_ids: set[int] = set()
    if plan is not None:
        existing_ids = set(session.scalars(select(ProductionPlanItem.product_id).where(
            ProductionPlanItem.production_plan_id == plan.id)))
    lock_product_rows(session, product_ids | existing_ids)
    products = get_product_references(session, product_ids)
    result = []
    for item in payload.items:
        product = products.get(item.product_id)
        if product is None:
            raise DomainError('product_missing', '产品不存在', status_code=404)
        if customer_id is not None and product.customer_id != customer_id:
            raise DomainError('plan_product_customer_mismatch', '工程产品必须属于订单客户')
        selected = [part.model_dump() for part in item.preparation_parts]
        flow, bom = read_product_design(session, product.id, item.version, selectable_only=True)
        nodes, _, _ = _route_specs(flow, bom, selected)
        resolve_execution_targets(session, nodes.values())
        result.append({'customer_id': product.customer_id, 'version': item.version, 'preparation_parts': selected,
            'customer_order_item_id': item.customer_order_item_id})
    return result


def _route_specs(flow_json, bom_items, selected):
    flow = ProcessFlowPayload.model_validate(preparation_flow(flow_json, bom_items, selected) if selected else flow_json)
    validate_outsource_processes(flow)
    parts = {part["id"]: part for part in bom_items}
    nodes = {node.id: node for node in flow.nodes}
    if any(node.type == 'part' and node.bom_item_id not in parts for node in flow.nodes):
        raise DomainError('plan_product_design_invalid', '正式流程引用的配件不在该版本 BOM 中')
    routes = material_routes(flow)
    if not routes:
        raise DomainError('plan_product_routes_missing', '产品版本缺少完整正式路线')
    return nodes, parts, routes


def validate_version_production_routes(flow_json, bom_items):
    nodes, parts, routes = _route_specs(flow_json, bom_items, [])
    routed_parts = {nodes[node_id].bom_item_id for route in routes for node_id in route.part_node_ids}
    if routed_parts != parts.keys():
        raise DomainError('product_routes_incomplete', '配件 BOM 中每个配件都需要有效的生产路线', status_code=409)


def create_plan_routes(session, item):
    flow, bom = product_design_values(item.design_version)
    nodes, parts, routes = _route_specs(flow, bom, item.preparation_parts)
    targets = resolve_execution_targets(session, nodes.values())
    for route in routes:
        members = sorted((parts[nodes[key].bom_item_id] for key in route.part_node_ids), key=lambda part: part["part_no"])
        assembly = len(members) > 1
        session.add(PlanProductRoute(
            production_plan_id=item.production_plan_id, plan_item_id=item.plan_item_id, product_id=item.product_id,
            material_node_id=route.material_node_id, department_node_id=route.department_node_id,
            department_code=nodes[route.department_node_id].department_code,
            execution_target_code=targets[route.department_node_id],
            part_no=" + ".join(part["part_no"] for part in members),
            part_name="（" + "+".join(part["part_name"] for part in members) + "）装配体" if assembly else members[0]["part_name"],
            unit_requirement=1 if assembly else members[0]["pcs"],
        ))


def lock_plan_products(session, plan_id):
    product_ids = session.scalars(select(ProductionPlanItem.product_id).where(
        ProductionPlanItem.production_plan_id == plan_id)).all()
    lock_product_rows(session, product_ids)


def item_key(order):
    return order.production_plan_id, order.plan_item_id


def route_key(order):
    return *item_key(order), order.material_node_id, order.department_node_id


def with_plan_design(statement):
    version = joinedload(ProductionPlanItem.design_version, innerjoin=True)
    return statement.options(version.selectinload(ProductVersion.bom_items), version.selectinload(ProductVersion.process_flow))


def plan_items(session, keys, *, with_design=False):
    if not keys:
        return {}
    statement = select(ProductionPlanItem).where(tuple_(ProductionPlanItem.production_plan_id, ProductionPlanItem.plan_item_id).in_(keys))
    return {item_key(item): item for item in session.scalars(with_plan_design(statement) if with_design else statement)}


def route_references(session, *, item_keys=None, route_keys=None):
    statement = select(PlanProductRoute)
    if item_keys is not None:
        if not item_keys:
            return {}
        statement = statement.where(tuple_(PlanProductRoute.production_plan_id, PlanProductRoute.plan_item_id).in_(item_keys))
    if route_keys is not None:
        if not route_keys:
            return {}
        statement = statement.where(tuple_(PlanProductRoute.production_plan_id, PlanProductRoute.plan_item_id,
            PlanProductRoute.material_node_id, PlanProductRoute.department_node_id).in_(route_keys))
    return {route_key(row): row for row in session.scalars(statement)}


def order_department_filter(code):
    return _order_operations_filter((code,))


def order_scope_filter(code, *, authorization_scope=None):
    return _order_operations_filter(selected_operations(code), execution_scope(authorization_scope or code))


def _order_operations_filter(codes, targets=None):
    return select(PlanProductRoute.product_id).where(
        PlanProductRoute.production_plan_id == DepartmentWorkOrder.production_plan_id,
        PlanProductRoute.plan_item_id == DepartmentWorkOrder.plan_item_id,
        PlanProductRoute.material_node_id == DepartmentWorkOrder.material_node_id,
        PlanProductRoute.department_node_id == DepartmentWorkOrder.department_node_id,
        PlanProductRoute.department_code.in_(codes),
        PlanProductRoute.execution_target_code.in_(targets) if targets is not None else True,
    ).exists()


def order_target_statement(order_id, operation_code=None):
    order, route = aliased(DepartmentWorkOrder), aliased(PlanProductRoute)
    statement = select(route.execution_target_code).select_from(order).join(route,
        (route.production_plan_id == order.production_plan_id) & (route.plan_item_id == order.plan_item_id)
        & (route.material_node_id == order.material_node_id) & (route.department_node_id == order.department_node_id)
    ).where(order.id == order_id)
    if operation_code is not None:
        statement = statement.where(route.department_code == operation_code)
    return statement.correlate_except(order, route)


def order_target_filter(order_id, scope):
    targets = execution_scope(scope)
    return order_target_statement(order_id).scalar_subquery().in_(targets) if targets is not None else True


def order_product_filter(keyword):
    return DepartmentWorkOrder.id.in_(matching_material_orders(keyword))


def execution_design(item):
    flow, bom = product_design_values(item.design_version)
    if item.preparation_parts:
        flow = preparation_flow(flow, bom, item.preparation_parts)
    return flow, bom


def plan_material_context(item):
    return material_context(*execution_design(item))


def material_context(flow_json, bom_items):
    flow = ProcessFlowPayload.model_validate(flow_json)
    bom = {part["id"]: part for part in bom_items}
    parts = {node.id: bom[node.bom_item_id] for node in flow.nodes if node.type == "part"}
    ranks = department_route_order(flow)
    routes = resolve_handoff_routes(flow)
    departments = {node.id: node.department_code for node in flow.nodes if node.type == 'department'}
    operation_identities = {node.id: (node.department_code, node.inspection_type) for node in flow.nodes if node.type == 'department'}
    occurrences = department_occurrences(routes, operation_identities, ranks)
    materials = {key: part["part_name"] for key, part in parts.items()}
    receipt_materials = {key: {key} for key in parts}
    requirements = {key: {key: 1} for key in parts}
    for route in material_routes(flow):
        receipt_materials[route.material_node_id] = {route.material_node_id, *route.part_node_ids}
        if route.material_node_id not in parts:
            requirements[route.material_node_id] = {key: parts[key]["pcs"] for key in route.part_node_ids}
        if route.material_node_id not in materials:
            members = sorted((parts[key] for key in route.part_node_ids), key=lambda part: part["part_no"])
            materials[route.material_node_id] = "（" + "+".join(part["part_name"] for part in members) + "）装配体"
    return {
        "departments": departments,
        "required_warehouse_nodes": {node.id for node in flow.nodes if node.type == 'department'
            and node.department_code == 'warehouse' and (node.requires_warehouse_receipt or node.operation_owner_id is not None)},
        "department_labels": {node.id: flow_operation_name(node) for node in flow.nodes if node.type == "department"},
        "department_occurrences": occurrences,
        "routes": routes, "ranks": ranks, "materials": materials,
        "receipt_materials": receipt_materials, "requirements": requirements,
        "product_requirements": {key: part["pcs"] for key, part in parts.items()},
        "parts": {key: {"part_no": part["part_no"], "part_name": part["part_name"]} for key, part in parts.items()},
    }


def material_number(context, material_node_id: str) -> str:
    parts = context["parts"]
    part_ids = context["requirements"][material_node_id]
    return compact_part_numbers(parts[part_id]["part_no"] for part_id in sorted(part_ids, key=lambda key: parts[key]["part_no"]))


def handoff_contexts(session, keys):
    return {key: plan_material_context(item) for key, item in plan_items(session, keys, with_design=True).items()}


def plan_department_orders(session, keys):
    return {key: department_route_order(ProcessFlowPayload.model_validate(execution_design(item)[0]))
            for key, item in plan_items(session, keys, with_design=True).items()}


def material_labels(session, order_ids):
    return {order_id: labels for order_id, (labels, _) in material_order_profiles(session, order_ids).items()}


def task_operation_label(context, order):
    name = context['department_labels'][order.department_node_id]
    occurrence = context['department_occurrences'][(order.material_node_id, order.department_node_id)]
    return f'{name} · 第{occurrence}次' if occurrence > 1 else name


def material_order_profiles(session, order_ids):
    if not order_ids:
        return {}
    orders = list(session.scalars(select(DepartmentWorkOrder).where(DepartmentWorkOrder.id.in_(order_ids))))
    items = plan_items(session, {item_key(order) for order in orders}, with_design=True)
    refs = route_references(session, route_keys={route_key(order) for order in orders})
    contexts = {key: plan_material_context(item) for key, item in items.items()}
    return {order.id: ({'version_value': items[item_key(order)].version_value, 'factory_code': items[item_key(order)].factory_code,
        'product_name': items[item_key(order)].product_name,
        'material_no': material_number(contexts[item_key(order)], order.material_node_id),
        'material_name': refs[route_key(order)].part_name}, task_operation_label(contexts[item_key(order)], order))
        for order in orders}
