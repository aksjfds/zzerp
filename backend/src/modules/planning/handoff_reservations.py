"""Pending handoffs reserve source units without creating material movements."""

from sqlalchemy import select

from modules.planning.persistence import DepartmentHandoffTicket


def pending_movements(session, order_ids, *, exclude_request_id=None):
    if not order_ids:
        return []
    statement = select(DepartmentHandoffTicket).where(DepartmentHandoffTicket.work_order_id.in_(order_ids),
        DepartmentHandoffTicket.kind == 'movement', DepartmentHandoffTicket.status == 'pending')
    if exclude_request_id is not None:
        statement = statement.where(DepartmentHandoffTicket.request_id != exclude_request_id)
    return list(session.scalars(statement))


def pending_issue_quantity(session, order_id, *, quality_status='good', unassigned_only=False, exclude_request_id=None):
    return sum(row.quantity * row.source_units_per_item
        for row in pending_movements(session, {order_id}, exclude_request_id=exclude_request_id)
        if row.payload['command'].get('quality_status', 'good') == quality_status
        and (not unassigned_only or row.payload['command'].get('assignment_id') is None))


def pending_assignment_quantities(session, assignments, *, exclude_request_id=None):
    ids = {row.id for row in assignments}
    result = {}
    for row in pending_movements(session, {row.work_order_id for row in assignments}, exclude_request_id=exclude_request_id):
        assignment_id = row.payload['command'].get('assignment_id')
        if assignment_id in ids:
            result[assignment_id] = result.get(assignment_id, 0) + row.quantity * row.source_units_per_item
    return result
