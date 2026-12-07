"""Count completion from terminal receipts, respecting each preparation part target."""

from sqlalchemy import and_, func, or_

from modules.planning.current_records import select_current
from modules.planning.persistence import (
    DepartmentWorkOrder,
    DepartmentWorkOrderMovement,
    ProductionPlanItem,
)
from modules.planning.plan_design import order_department_filter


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
        key = (order['production_plan_id'], order['plan_item_id'])
        completed = min(int(quantity), order['plan_quantity']) if order['preparation_type'] == 'parts' else int(quantity)
        result[key] = result.get(key, 0) + completed
    return result


def plan_completion(session, plan_ids):
    if not plan_ids:
        return {}, {}
    order, movement = DepartmentWorkOrder, DepartmentWorkOrderMovement
    item = ProductionPlanItem
    parts = func.jsonb_array_length(item.preparation_parts) > 0
    statement = (select_current(order.production_plan_id, order.plan_item_id, order.material_node_id, parts,
        order.plan_quantity, func.sum(movement.quantity)).select_from(order)
        .join(movement, movement.work_order_id == order.id)
        .join(item, and_(item.production_plan_id == order.production_plan_id, item.plan_item_id == order.plan_item_id))
        .where(order.production_plan_id.in_(plan_ids), movement.direction == 'receipt',
            or_(order_department_filter('finished'), and_(parts, order_department_filter('warehouse'))))
        .group_by(order.id, order.production_plan_id, order.plan_item_id, order.material_node_id, parts, order.plan_quantity))
    completed, completed_parts = {}, {}
    for plan_id, product_id, material, is_parts, target, quantity in session.execute(statement):
        key = (plan_id, product_id)
        done = int(quantity)
        if is_parts:
            done = min(done, target)
            completed_parts[(*key, material)] = done
        completed[key] = completed.get(key, 0) + done
    return completed, completed_parts
