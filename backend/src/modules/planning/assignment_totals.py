"""Assignment reservations share the parent work order's material units."""

from sqlalchemy import func

from modules.errors import DomainError
from modules.planning.current_records import select_current
from modules.planning.handoff_reservations import pending_assignment_quantities
from modules.planning.persistence import DepartmentWorkOrderMovement, WorkshopAssignment


def issued_quantities(session, assignment_ids):
    if not assignment_ids:
        return {}
    return {assignment_id: int(quantity) for assignment_id, quantity in session.execute(
        select_current(DepartmentWorkOrderMovement.assignment_id, func.sum(DepartmentWorkOrderMovement.quantity))
        .where(DepartmentWorkOrderMovement.assignment_id.in_(assignment_ids))
        .group_by(DepartmentWorkOrderMovement.assignment_id))}


def reserved_quantities(session, order_ids):
    assignments = list(session.scalars(select_current(WorkshopAssignment).where(
        WorkshopAssignment.work_order_id.in_(order_ids), WorkshopAssignment.qc_receipt_id.is_(None))))
    issued = issued_quantities(session, {row.id for row in assignments})
    result = {}
    for row in assignments:
        result[row.work_order_id] = result.get(row.work_order_id, 0) + row.quantity - issued.get(row.id, 0)
    return result


def load_assignment(session, assignment_id, order):
    row = session.scalar(select_current(WorkshopAssignment).where(WorkshopAssignment.id == assignment_id, WorkshopAssignment.qc_receipt_id.is_(None)))
    if row is None or row.work_order_id != order.id:
        raise DomainError('assignment_denied', '派工不存在、已撤回或不属于此工单', status_code=403)
    return row


def remaining_quantity(session, assignment, *, exclude_request_id=None):
    pending = pending_assignment_quantities(session, [assignment], exclude_request_id=exclude_request_id)
    return assignment.quantity - issued_quantities(session, {assignment.id}).get(assignment.id, 0) - pending.get(assignment.id, 0)
