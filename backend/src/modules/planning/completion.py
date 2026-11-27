"""Count completion from terminal receipts, respecting each preparation part target."""

from sqlalchemy import and_, func, or_

from modules.planning.current_records import select_current
from modules.planning.persistence import (
    DepartmentWorkOrder,
    DepartmentWorkOrderMovement,
    ProductionPlan,
)
from modules.planning.snapshots import order_department_filter


def completed_quantities(session, orders):
    finished = {order['id']: order for order in orders if order['department_code'] == 'finished'
                or (order['department_code'] == 'warehouse' and order['preparation_type'] == 'parts')}
    if not finished:
        return {}
    rows = session.execute(select_current(DepartmentWorkOrderMovement.work_order_id, func.sum(DepartmentWorkOrderMovement.quantity))
        .where(DepartmentWorkOrderMovement.work_order_id.in_(finished), DepartmentWorkOrderMovement.direction == 'receipt')
        .group_by(DepartmentWorkOrderMovement.work_order_id))
    result = {}
    for order_id, quantity in rows:
        order = finished[order_id]
        key = (order['production_plan_id'], order['product_id'])
        completed = min(int(quantity), order['plan_quantity']) if order['preparation_type'] == 'parts' else int(quantity)
        result[key] = result.get(key, 0) + completed
    return result


def completed_for_plans(session, plan_ids):
    if not plan_ids:
        return {}
    order, movement = DepartmentWorkOrder, DepartmentWorkOrderMovement
    statement = select_current(order.production_plan_id, order.product_id, ProductionPlan.preparation_type, order.plan_quantity, func.sum(movement.quantity)
        ).select_from(order).join(movement, movement.work_order_id == order.id
        ).join(ProductionPlan, ProductionPlan.id == order.production_plan_id
        ).where(order.production_plan_id.in_(plan_ids), or_(order_department_filter('finished'),
            and_(ProductionPlan.preparation_type == 'parts', order_department_filter('warehouse'))),
                movement.direction == 'receipt').group_by(order.production_plan_id, order.product_id, order.id, ProductionPlan.preparation_type, order.plan_quantity)
    result = {}
    for plan_id, product_id, preparation_type, target, quantity in session.execute(statement):
        key = (plan_id, product_id)
        completed = min(int(quantity), target) if preparation_type == 'parts' else int(quantity)
        result[key] = result.get(key, 0) + completed
    return result


def completed_parts(session, plan_ids):
    if not plan_ids:
        return {}
    order, movement = DepartmentWorkOrder, DepartmentWorkOrderMovement
    rows = session.execute(select_current(order.production_plan_id, order.product_id, order.material_node_id,
        order.plan_quantity, func.sum(movement.quantity)).join(movement, movement.work_order_id == order.id)
        .join(ProductionPlan, ProductionPlan.id == order.production_plan_id).where(order.production_plan_id.in_(plan_ids),
            ProductionPlan.preparation_type == 'parts', order_department_filter('warehouse'), movement.direction == 'receipt')
        .group_by(order.id, order.production_plan_id, order.product_id, order.material_node_id, order.plan_quantity))
    return {(plan, product, material): min(int(quantity), target) for plan, product, material, target, quantity in rows}
