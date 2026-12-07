from domain.production_operations import operating_department
from domain.production_scope import execution_scope, workshop_scope
from sqlalchemy import BigInteger, cast, func, or_, select

from modules.errors import DomainError
from modules.planning.persistence import DepartmentHandoffTicket, WorkshopAssignment
from modules.planning.plan_design import order_target_statement


def handoff_side_filter(scope, *, incoming):
    targets = execution_scope(scope)
    if targets is None:
        return True
    ticket = DepartmentHandoffTicket
    order_id = ticket.target_work_order_id if incoming else ticket.work_order_id
    operation = ticket.target_department_code if incoming else ticket.department_code
    target = func.coalesce(order_target_statement(order_id, operation).scalar_subquery(), operation)
    allowed = target.in_(targets)
    if not incoming:
        assignment_id = cast(ticket.payload['command']['assignment_id'].as_string(), BigInteger)
        authorized_assignment = select(WorkshopAssignment.id).where(
            WorkshopAssignment.id == assignment_id, WorkshopAssignment.workshop_code.in_(workshop_scope(scope))
        ).correlate(ticket).exists()
        allowed = allowed & or_(assignment_id.is_(None), authorized_assignment)
    return allowed


def require_handoff_access(session, ticket, scope, *, sender_only=False):
    if scope is None:
        return
    sides = []
    if operating_department(ticket.department_code) == scope:
        sides.append(handoff_side_filter(scope, incoming=False))
    if not sender_only and operating_department(ticket.target_department_code) == scope:
        sides.append(handoff_side_filter(scope, incoming=True))
    if not sides or not session.scalar(
        select(DepartmentHandoffTicket.id).where(DepartmentHandoffTicket.id == ticket.id, or_(*sides))
    ):
        raise DomainError('handoff_execution_denied', '无权办理此执行节点或车间的交接票', status_code=403)
