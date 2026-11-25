"""Completed products are counted once from real finished-goods receipts."""

from sqlalchemy import func

from modules.planning.current_records import select_current
from modules.planning.persistence import (
    DepartmentWorkOrder,
    DepartmentWorkOrderMovement,
)
from modules.planning.snapshots import order_department_filter


def completed_quantities(session, orders):
    finished = {order['id']: order for order in orders if order['department_code'] == 'finished'}
    if not finished:
        return {}
    rows = session.execute(select_current(DepartmentWorkOrderMovement.work_order_id, func.sum(DepartmentWorkOrderMovement.quantity))
        .where(DepartmentWorkOrderMovement.work_order_id.in_(finished), DepartmentWorkOrderMovement.direction == 'receipt')
        .group_by(DepartmentWorkOrderMovement.work_order_id))
    result = {}
    for order_id, quantity in rows:
        order = finished[order_id]
        key = (order['production_plan_id'], order['product_id'])
        result[key] = result.get(key, 0) + int(quantity)
    return result


def completed_for_plans(session, plan_ids):
    if not plan_ids:
        return {}
    order, movement = DepartmentWorkOrder, DepartmentWorkOrderMovement
    statement = select_current(order.production_plan_id, order.product_id, func.sum(movement.quantity)
        ).select_from(order).join(movement, movement.work_order_id == order.id
        ).where(order.production_plan_id.in_(plan_ids), order_department_filter('finished'),
                movement.direction == 'receipt').group_by(order.production_plan_id, order.product_id)
    return {(plan_id, product_id): int(quantity) for plan_id, product_id, quantity in session.execute(statement)}
