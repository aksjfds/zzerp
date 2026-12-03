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


def pending_issue_quantities(session, order_ids, *, unassigned_only=False, exclude_request_id=None):
    quantities = {}
    for row in pending_movements(session, order_ids, exclude_request_id=exclude_request_id):
        command = row.payload['command']
        if unassigned_only and command.get('assignment_id') is not None:
            continue
        key = (row.work_order_id, command.get('quality_status', 'good'))
        quantities[key] = quantities.get(key, 0) + row.quantity * row.source_units_per_item
    return quantities


def pending_issue_quantity(session, order_id, *, quality_status='good', unassigned_only=False, exclude_request_id=None):
    return pending_issue_quantities(session, {order_id}, unassigned_only=unassigned_only,
        exclude_request_id=exclude_request_id).get((order_id, quality_status), 0)


def pending_rework_returns(session, case_ids):
    if not case_ids:
        return set()
    ticket = DepartmentHandoffTicket
    case_id = ticket.payload['ticket_id'].as_integer()
    return set(session.scalars(select(case_id).where(
        ticket.kind == 'rework', ticket.status == 'pending', case_id.in_(case_ids))))


def pending_assignment_quantities(session, assignments, *, exclude_request_id=None):
    ids = {row.id for row in assignments}
    result = {}
    for row in pending_movements(session, {row.work_order_id for row in assignments}, exclude_request_id=exclude_request_id):
        assignment_id = row.payload['command'].get('assignment_id')
        if assignment_id in ids:
            result[assignment_id] = result.get(assignment_id, 0) + row.quantity * row.source_units_per_item
    return result
