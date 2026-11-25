"""Grinding-only material allocation with immutable worker/process snapshots."""

from database import SessionLocal
from domain.time import business_iso
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from modules.errors import DomainError
from modules.grinding.read_api import active_name
from modules.planning.assignment_totals import issued_quantities, load_assignment
from modules.planning.current_records import require_effective, select_current
from modules.planning.handoff_reservations import pending_assignment_quantities
from modules.planning.handoffs import order_context
from modules.planning.issue_limits import available_issue_quantity
from modules.planning.persistence import DepartmentWorkOrder, GrindingAssignment
from modules.planning.queries import load_plan
from modules.planning.work_order_access import (
    load_scoped_order,
    require_product_unfrozen,
)


def serialize_assignment(row, issued, pending=0):
    return {'id': row.id, 'worker_id': row.worker_id, 'process_id': row.process_id,
        'worker_name': row.worker_name, 'process_name': row.process_name, 'quantity': str(row.quantity),
        'issued_quantity': str(issued), 'remaining_quantity': str(row.quantity - issued - pending),
        'created_at': business_iso(row.created_at), 'note': row.note}


def order_assignments(session, order_ids):
    rows = list(session.scalars(select_current(GrindingAssignment).where(
        GrindingAssignment.work_order_id.in_(order_ids)).order_by(GrindingAssignment.id)))
    issued = issued_quantities(session, {row.id for row in rows})
    pending = pending_assignment_quantities(session, rows)
    result = {}
    for row in rows:
        result.setdefault(row.work_order_id, []).append(serialize_assignment(row, issued.get(row.id, 0), pending.get(row.id, 0)))
    return result


def create_assignment(order_id, payload, *, department_scope, actor_user_id):
    if department_scope != 'grinding':
        raise DomainError('assignment_operator_denied', '仅磨房可派工', status_code=403)
    try:
        with SessionLocal.begin() as session:
            order = load_scoped_order(session, order_id, department_scope)
            plan = load_plan(session, order.production_plan_id, for_update=True)
            order = load_scoped_order(session, order_id, department_scope)
            previous = session.scalar(select(GrindingAssignment).where(GrindingAssignment.request_id == payload.request_id))
            if previous is not None:
                require_effective(previous)
                if (previous.work_order_id, previous.worker_id, previous.process_id, previous.quantity, previous.note, previous.actor_user_id) != (
                    order.id, payload.worker_id, payload.process_id, payload.quantity, payload.note, actor_user_id):
                    raise DomainError('assignment_request_conflict', '提交标识已用于其他派工', status_code=409)
                issued = issued_quantities(session, {previous.id}).get(previous.id, 0)
                return serialize_assignment(previous, issued)
            if plan.status != 'confirmed':
                raise DomainError('assignment_plan_closed', '仅已确认计划允许派工', status_code=409)
            require_product_unfrozen(session, order)
            context, _ = order_context(session, order)
            available = available_issue_quantity(session, order, context, 'grinding')
            if payload.quantity > available:
                raise DomainError('assignment_quantity_exceeded', f'领料不能超过尚未派工的可用数量 {max(available, 0)}', path='quantity')
            row = GrindingAssignment(work_order_id=order.id, worker_id=payload.worker_id, process_id=payload.process_id,
                worker_name=active_name(session, 'worker', payload.worker_id), process_name=active_name(session, 'process', payload.process_id),
                quantity=payload.quantity, request_id=payload.request_id, actor_user_id=actor_user_id, note=payload.note)
            session.add(row)
            session.flush()
            return serialize_assignment(row, 0)
    except IntegrityError as exc:
        raise DomainError('assignment_conflict', '派工记录冲突，请刷新后重试', status_code=409) from exc


def prepare_assignment_issue(session, order, payload, context):
    if payload.worker_id is not None or payload.process_id is not None or payload.document_type != 'normal':
        raise DomainError('assignment_metadata_owned', '工人和工艺由派工单确定，一级出料为普通单', status_code=400)
    if payload.assignment_id is None:
        return None, payload
    if payload.direction != 'issue' or payload.quality_status != 'good' or context['departments'][order.department_node_id] != 'grinding':
        raise DomainError('assignment_issue_denied', '派工仅用于所属磨房工单的正常出料', status_code=403)
    assignment = load_assignment(session, payload.assignment_id, order)
    target = session.get(DepartmentWorkOrder, payload.target_work_order_id) if payload.target_work_order_id else None
    target_code = context['departments'].get(target.department_node_id) if target else None
    if target_code == 'qc':
        payload = payload.model_copy(update={'document_type': 'piecework', 'worker_id': assignment.worker_id, 'process_id': assignment.process_id})
    return assignment, payload
