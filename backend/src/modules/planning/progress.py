"""Plan-paged, read-only production progress from real department orders."""

from query_filters import search_term
from sqlalchemy import func, select

from database import SessionLocal
from modules.customer_orders.order_api import order_source_records
from modules.engineering.model_api import Product, ProductVersion
from modules.errors import DomainError
from modules.planning.completion import completed_quantities, plan_completion
from modules.planning.persistence import (
    DepartmentWorkOrder,
    PlanProductRoute,
    ProductionPlan,
    ProductionPlanItem,
)
from modules.planning.plan_design import (
    handoff_contexts,
    item_key,
    material_number,
    order_product_filter,
    plan_items,
    plan_material_context,
)
from modules.planning.work_orders import serialize_work_orders
from modules.sales.customer_api import customer_names_by_ids


def group_progress(orders, route_orders, product_ids, plan_quantities):
    products = {}
    for order in orders:
        product = products.setdefault(order["plan_item_id"], {"product_id": order["product_id"],
            'plan_item_id': order['plan_item_id'], 'version_value': order['version_value'],
            "factory_code": order["factory_code"], "product_name": order["product_name"],
            "order_quantity": order["order_quantity"],
            "preparation_type": order['preparation_type'],
            "plan_quantity": plan_quantities[order["plan_item_id"]], "materials": {}})
        group_id = f"finished:{order['product_id']}" if order["department_code"] == "finished" else order["material_node_id"]
        material = product["materials"].setdefault(group_id, {
            "material_node_id": group_id, "part_no": order["part_no"],
            "part_name": order["part_name"], "order_quantity": order["order_quantity"],
            "plan_quantity": order["plan_quantity"], "work_orders": []})
        material["work_orders"].append(order)
    result = []
    for product_id in product_ids:
        if product_id not in products:
            continue
        product = products[product_id]
        ranks = route_orders[product_id]
        materials = list(product["materials"].values())
        for material in materials:
            if any(order["department_node_id"] not in ranks for order in material["work_orders"]):
                raise DomainError("progress_route_missing", "工单部门不在计划执行流程中", status_code=409)
            material["work_orders"].sort(key=lambda order: (
                ranks[order["department_node_id"]], order["id"]))
        materials.sort(key=lambda material: (
            min(ranks[order["department_node_id"]] for order in material["work_orders"]),
            material["part_no"], material["material_node_id"]))
        for material in materials:
            for order in material['work_orders']:
                order['schedule_rank'] = ranks[order['department_node_id']]
        product["materials"] = materials
        result.append(product)
    return result


def list_production_progress(page, page_size, *, department_scope, plan_no=None, product_keyword=None, plan_id=None,
                             plan_item_id=None, summary=False, table_filters=None):
    if department_scope is not None:
        raise DomainError("progress_access_denied", "生产账号仅可查看所属部门工单", status_code=403)
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        conditions = [ProductionPlan.status != "draft", ProductionPlan.confirmed_at.is_not(None)]
        if plan_id is not None:
            conditions.append(ProductionPlan.id == plan_id)
        elif plan_no:
            conditions.append(ProductionPlan.plan_no.ilike(f"%{plan_no.strip()}%"))
        if plan_id is None and product_keyword:
            conditions.append(order_product_filter(product_keyword))
        term = search_term(table_filters)
        if term:
            conditions.append(ProductionPlan.plan_no.icontains(term, autoescape=True) | order_product_filter(term))
        statement = select(ProductionPlan.id).where(*conditions)
        if plan_id is None:
            statement = statement.join(DepartmentWorkOrder, DepartmentWorkOrder.production_plan_id == ProductionPlan.id).distinct()
        plan_query = statement.subquery()
        total = session.scalar(select(func.count()).select_from(plan_query)) or 0
        plan_ids = list(session.scalars(select(plan_query.c.id)
            .order_by(plan_query.c.id.desc()).offset((page-1)*page_size).limit(page_size)))
        if not plan_ids:
            return [], total
        if summary:
            return progress_summaries(session, plan_ids, plan_id), total
        rows = session.execute(select(DepartmentWorkOrder, ProductionPlan, ProductionPlanItem.plan_quantity)
            .select_from(DepartmentWorkOrder)
            .join(ProductionPlan, ProductionPlan.id == DepartmentWorkOrder.production_plan_id)
            .join(ProductionPlanItem,
                  (ProductionPlanItem.production_plan_id == DepartmentWorkOrder.production_plan_id)
                  & (ProductionPlanItem.plan_item_id == DepartmentWorkOrder.plan_item_id))
            .where(*conditions, ProductionPlan.id.in_(plan_ids),
                   DepartmentWorkOrder.plan_item_id == plan_item_id if plan_item_id is not None else True)).all()
        plan_quantities = {item_key(order): quantity for order, plan, quantity in rows}
        rows = [(order, plan) for order, plan, quantity in rows]
        items = plan_items(session, {item_key(order) for order, plan in rows}, with_design=True)
        contexts = {key: plan_material_context(item) for key, item in items.items()}
        orders = serialize_work_orders(session, rows, include_components=False, include_assignments=False,
                                       items=items, contexts=contexts)
        attach_progress_connections(orders, contexts)
        route_orders = {key: context['ranks'] for key, context in contexts.items()}
        progress = group_plan_progress(orders, route_orders, plan_ids, plan_quantities)
        completed = completed_quantities(session, orders)
        for plan in progress:
            for product in plan['products']:
                product['completed_quantity'] = str(completed.get((plan['production_plan_id'], product['plan_item_id']), 0))
        if plan_id is not None:
            progress = focused_progress(session, plan_id, progress)
        return progress, total


def progress_summaries(session, plan_ids, focus_plan_id):
    order, plan, item, route = DepartmentWorkOrder, ProductionPlan, ProductionPlanItem, PlanProductRoute
    rows = session.execute(select(plan, item.plan_item_id, item.product_id, item.customer_order_item_id, ProductVersion.value, Product.factory_code, Product.product_name,
        item.plan_quantity, func.jsonb_array_length(item.preparation_parts), route.material_node_id,
        route.department_code, route.part_no, route.part_name).select_from(order)
        .join(plan, plan.id == order.production_plan_id)
        .join(item, (item.production_plan_id == order.production_plan_id) & (item.plan_item_id == order.plan_item_id))
        .join(Product, Product.id == item.product_id)
        .join(ProductVersion, (ProductVersion.product_id == item.product_id) & (ProductVersion.version == item.version))
        .join(route, (route.production_plan_id == order.production_plan_id) & (route.plan_item_id == order.plan_item_id)
            & (route.material_node_id == order.material_node_id) & (route.department_node_id == order.department_node_id))
        .where(plan.id.in_(plan_ids)).distinct()).all()
    customers = customer_names_by_ids(session, {row[0].customer_id for row in rows})
    sources = order_source_records(session, {row[0].customer_order_id for row in rows if row[0].kind == 'order'})
    completed, _ = plan_completion(session, plan_ids)
    combined = handoff_contexts(session, {(row[0].id, row.plan_item_id) for row in rows
        if row.department_code != 'finished' and ' + ' in row.part_no})
    plans, products, materials = {}, {}, {}
    for data, plan_item_id, product_id, order_item_id, version, factory_code, name, target, part_count, node, department, part_no, part_name in rows:
        key = (data.id, plan_item_id)
        plans.setdefault(data.id, {'production_plan_id': data.id, 'plan_no': data.plan_no,
            'customer_name': customers.get(data.customer_id, '跨客户备料'), 'products': []})
        if key not in products:
            sources_for_plan = sources[data.customer_order_id]['quantities'] if data.kind == 'order' else {}
            products[key] = {'product_id': product_id, 'plan_item_id': plan_item_id, 'version_value': version, 'factory_code': factory_code, 'product_name': name,
                'order_quantity': sources_for_plan.get(order_item_id), 'plan_quantity': target,
                'preparation_type': ('parts' if part_count else 'finished') if data.kind == 'stock' else None,
                'completed_quantity': str(completed.get(key, 0)), 'materials': [],
                'plan_status': data.status, 'can_schedule': False}
            plans[data.id]['products'].append(products[key])
            materials[key] = {}
        product = products[key]
        product['can_schedule'] |= department != 'warehouse' and data.status == 'confirmed'
        if department == 'finished':
            materials[key][('finished', product_id)] = {'part_no': factory_code, 'part_name': '成品'}
        else:
            number = material_number(combined[key], node) if ' + ' in part_no else part_no
            materials[key][('material', node)] = {'part_no': number, 'part_name': part_name}
    for key, product in products.items():
        product['search_materials'] = list(materials[key].values())
    progress = [plans[plan_id] for plan_id in plan_ids if plan_id in plans]
    for plan_data in progress:
        plan_data['products'].sort(key=lambda product: product['plan_item_id'])
    return focused_progress(session, focus_plan_id, progress) if focus_plan_id is not None else progress


def focused_progress(session, plan_id, progress):
    plan = session.get(ProductionPlan, plan_id)
    if plan is None:
        return []
    if not progress:
        customers = customer_names_by_ids(session, {plan.customer_id})
        progress = [{'production_plan_id': plan.id, 'plan_no': plan.plan_no,
                     'customer_name': customers.get(plan.customer_id, '跨客户备料'), 'products': []}]
    products = progress[0]['products']
    products.sort(key=lambda item: item['plan_item_id'])
    return progress


def attach_progress_connections(orders, contexts):
    by_route = {(order['production_plan_id'], order['plan_item_id'], order['material_node_id'], order['department_node_id']): order['id']
                for order in orders}
    for item, context in contexts.items():
        if any((*item, *key) not in by_route for key in context['routes'].successors):
            raise DomainError('progress_target_missing', '生产路线工单不完整，无法展示完整进度', status_code=409)
    for order in orders:
        item = (order['production_plan_id'], order['plan_item_id'])
        key = (order['material_node_id'], order['department_node_id'])
        routes = contexts[item]['routes'].successors
        if key not in routes:
            raise DomainError('progress_route_missing', '工单不在计划执行路线中，无法展示完整进度', status_code=409)
        successors = routes[key]
        if any((*item, *target) not in by_route for target in successors):
            raise DomainError('progress_target_missing', '生产路线的下游工单缺失，无法展示完整进度', status_code=409)
        order['downstream_work_order_ids'] = [by_route[(*item, *target)] for target in sorted(successors)]


def group_plan_progress(orders, route_orders, plan_ids, plan_quantities):
    by_plan = {}
    for order in orders:
        by_plan.setdefault(order["production_plan_id"], []).append(order)
    result = []
    for plan_id in plan_ids:
        plan_orders = by_plan.get(plan_id, [])
        if not plan_orders:
            continue
        products = sorted({order["plan_item_id"] for order in plan_orders})
        result.append({"production_plan_id": plan_id, "plan_no": plan_orders[0]["plan_no"],
            "customer_name": plan_orders[0]["customer_name"],
            "products": group_progress(plan_orders, {product_id: route_orders[(plan_id, product_id)] for product_id in products}, products,
                {product_id: plan_quantities[(plan_id, product_id)] for product_id in products})})
    return result
