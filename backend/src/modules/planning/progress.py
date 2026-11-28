"""Plan-paged, read-only production progress from real department orders."""

from database import SessionLocal
from query_filters import search_term
from sqlalchemy import func, select

from modules.errors import DomainError
from modules.planning.completion import completed_quantities
from modules.planning.persistence import (
    DepartmentWorkOrder,
    ProductionPlan,
    ProductionPlanItem,
)
from modules.planning.snapshots import (
    handoff_contexts,
    item_key,
    order_product_filter,
    snapshot_department_orders,
)
from modules.planning.work_orders import serialize_work_orders
from modules.sales.customer_api import customer_names_by_ids


def group_progress(orders, route_orders, product_ids, plan_quantities):
    products = {}
    for order in orders:
        product = products.setdefault(order["product_id"], {"product_id": order["product_id"],
            "factory_code": order["factory_code"], "product_name": order["product_name"],
            "order_quantity": order["order_quantity"],
            "preparation_type": order['preparation_type'],
            "plan_quantity": plan_quantities[order["product_id"]], "materials": {}})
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
                raise DomainError("progress_route_missing", "工单部门不在计划快照流程中", status_code=409)
            material["work_orders"].sort(key=lambda order: (
                ranks[order["department_node_id"]], order["id"]))
        materials.sort(key=lambda material: (
            min(ranks[order["department_node_id"]] for order in material["work_orders"]),
            material["part_no"], material["material_node_id"]))
        schedule_groups = {}
        for material in materials:
            for order in material['work_orders']:
                if order['department_code'] != 'warehouse':
                    schedule_groups.setdefault(order['material_node_id'], []).append(order)
        for group in schedule_groups.values():
            group.sort(key=lambda order: (ranks[order['department_node_id']], order['id']))
            for index, order in enumerate(group):
                order['schedule_following_ids'] = [target['id'] for target in group[index:]]
        product["materials"] = materials
        result.append(product)
    return result


def list_production_progress(page, page_size, *, department_scope, plan_no=None, product_keyword=None, plan_id=None, table_filters=None):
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
        rows = session.execute(select(DepartmentWorkOrder, ProductionPlan, ProductionPlanItem.plan_quantity)
            .select_from(DepartmentWorkOrder)
            .join(ProductionPlan, ProductionPlan.id == DepartmentWorkOrder.production_plan_id)
            .join(ProductionPlanItem,
                  (ProductionPlanItem.production_plan_id == DepartmentWorkOrder.production_plan_id)
                  & (ProductionPlanItem.product_id == DepartmentWorkOrder.product_id))
            .where(*conditions, ProductionPlan.id.in_(plan_ids))).all()
        plan_quantities = {(plan.id, order.product_id): quantity for order, plan, quantity in rows}
        rows = [(order, plan) for order, plan, quantity in rows]
        orders = serialize_work_orders(session, rows, include_components=False)
        contexts = handoff_contexts(session, {item_key(order) for order, plan in rows})
        attach_progress_connections(orders, contexts)
        route_orders = snapshot_department_orders(session, {item_key(order) for order, plan in rows})
        progress = group_plan_progress(orders, route_orders, plan_ids, plan_quantities)
        completed = completed_quantities(session, orders)
        for plan in progress:
            for product in plan['products']:
                product['completed_quantity'] = str(completed.get((plan['production_plan_id'], product['product_id']), 0))
        if plan_id is not None:
            progress = focused_progress(session, plan_id, progress)
        return progress, total


def focused_progress(session, plan_id, progress):
    plan = session.get(ProductionPlan, plan_id)
    if plan is None:
        return []
    if not progress:
        customers = customer_names_by_ids(session, {plan.customer_id})
        progress = [{'production_plan_id': plan.id, 'plan_no': plan.plan_no,
                     'customer_name': customers.get(plan.customer_id, '跨客户备料'), 'products': []}]
    products = progress[0]['products']
    products.sort(key=lambda item: item['product_id'])
    return progress


def attach_progress_connections(orders, contexts):
    by_route = {(order['production_plan_id'], order['product_id'], order['material_node_id'], order['department_node_id']): order['id']
                for order in orders}
    for item, context in contexts.items():
        if any((*item, *key) not in by_route for key in context['routes'].successors):
            raise DomainError('progress_target_missing', '生产路线工单不完整，无法展示完整进度', status_code=409)
    for order in orders:
        item = (order['production_plan_id'], order['product_id'])
        key = (order['material_node_id'], order['department_node_id'])
        routes = contexts[item]['routes'].successors
        if key not in routes:
            raise DomainError('progress_route_missing', '工单不在计划快照路线中，无法展示完整进度', status_code=409)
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
        products = sorted({order["product_id"] for order in plan_orders})
        result.append({"production_plan_id": plan_id, "plan_no": plan_orders[0]["plan_no"],
            "customer_name": plan_orders[0]["customer_name"],
            "products": group_progress(plan_orders, {product_id: route_orders[(plan_id, product_id)] for product_id in products}, products,
                {product_id: plan_quantities[(plan_id, product_id)] for product_id in products})})
    return result
