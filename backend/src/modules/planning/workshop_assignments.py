"""Workshop allocation under the parent plan lock."""

from database import SessionLocal
from domain.production_operations import WORKSHOP_ASSIGNMENT_OPERATIONS
from domain.production_scope import workshop_scope
from domain.time import business_iso
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from modules.errors import DomainError
from modules.organization.read_api import assignment_workshops, workshop_choices
from modules.organization.staff_api import active_staff_name
from modules.planning.assignment_totals import issued_quantities, load_assignment
from modules.planning.current_records import require_effective, select_current
from modules.planning.handoff_reservations import pending_assignment_quantities
from modules.planning.handoffs import order_context
from modules.planning.issue_limits import available_issue_quantity
from modules.planning.persistence import DepartmentWorkOrder, WorkshopAssignment
from modules.planning.plan_design import order_target_statement
from modules.planning.queries import load_plan
from modules.planning.work_order_access import (
    load_scoped_order,
    require_product_unfrozen,
    require_workshop,
)


def serialize_assignment(row, issued, pending=0, workshop_name=None):
    return {'id': row.id, 'worker_id': row.worker_id, 'process_id': row.process_id,
        'workshop_code': row.workshop_code, 'workshop_name': workshop_name or row.workshop_code,
        'worker_name': row.worker_name, 'process_name': row.process_name, 'quantity': str(row.quantity),
        'issued_quantity': str(issued), 'remaining_quantity': str(row.quantity - issued - pending),
        'created_at': business_iso(row.created_at), 'note': row.note}


def order_assignments(session, order_ids, scope=None):
    if not order_ids:
        return {}
    allowed = workshop_scope(scope)
    query = select_current(WorkshopAssignment).where(WorkshopAssignment.work_order_id.in_(order_ids), WorkshopAssignment.qc_receipt_id.is_(None))
    if allowed is not None:
        query = query.where(WorkshopAssignment.workshop_code.in_(allowed))
    rows = list(session.scalars(query.order_by(WorkshopAssignment.id)))
    issued = issued_quantities(session, {row.id for row in rows})
    pending = pending_assignment_quantities(session, rows)
    result = {}
    names = {choice['code']: choice['name'] for choice in workshop_choices(session, codes={row.workshop_code for row in rows})}
    for row in rows:
        result.setdefault(row.work_order_id, []).append(serialize_assignment(row, issued.get(row.id, 0), pending.get(row.id, 0), names[row.workshop_code]))
    return result


def create_assignment(order_id, payload, *, department_scope, actor_user_id):
    if department_scope is None:
        raise DomainError('assignment_operator_denied', '仅生产部门可派工', status_code=403)
    try:
        with SessionLocal.begin() as session:
            order = load_scoped_order(session, order_id, department_scope)
            plan = load_plan(session, order.production_plan_id, for_update=True)
            order = load_scoped_order(session, order_id, department_scope)
            shop = select_assignment_workshop(session, order.id, payload.workshop_code, department_scope)
            previous = session.scalar(select(WorkshopAssignment).where(WorkshopAssignment.request_id == payload.request_id))
            if previous is not None:
                require_effective(previous)
                if (previous.work_order_id, previous.workshop_code, previous.worker_id, previous.process_id, previous.quantity, previous.note, previous.actor_user_id, previous.qc_receipt_id) != (
                    order.id, payload.workshop_code, payload.worker_id, payload.process_id, payload.quantity, payload.note, actor_user_id, None):
                    raise DomainError('assignment_request_conflict', '提交标识已用于其他派工', status_code=409)
                issued = issued_quantities(session, {previous.id}).get(previous.id, 0)
                return serialize_assignment(previous, issued, workshop_name=shop['name'])
            if plan.status != 'confirmed':
                raise DomainError('assignment_plan_closed', '仅已确认计划允许派工', status_code=409)
            require_product_unfrozen(session, order)
            context, _ = order_context(session, order)
            operation = context['departments'][order.department_node_id]
            if operation not in WORKSHOP_ASSIGNMENT_OPERATIONS:
                raise DomainError('assignment_operation_denied', '当前工序任务须使用对应派工入口', status_code=403)
            available = available_issue_quantity(session, order, context, operation)
            if payload.quantity > available:
                raise DomainError('assignment_quantity_exceeded', f'领料不能超过尚未派工的可用数量 {max(available, 0)}', path='quantity')
            row = new_assignment(session, order.id, payload, actor_user_id)
            session.add(row)
            session.flush()
            return serialize_assignment(row, 0, workshop_name=shop['name'])
    except IntegrityError as exc:
        raise DomainError('assignment_conflict', '派工记录冲突，请刷新后重试', status_code=409) from exc


def new_assignment(session, order_id, payload, actor_user_id, *, receipt_id=None):
    return WorkshopAssignment(work_order_id=order_id, workshop_code=payload.workshop_code,
        worker_id=payload.worker_id, process_id=payload.process_id, qc_receipt_id=receipt_id,
        worker_name=active_staff_name(session, 'workers', payload.worker_id, payload.workshop_code),
        process_name=active_staff_name(session, 'processes', payload.process_id, payload.workshop_code),
        quantity=payload.quantity, request_id=payload.request_id, actor_user_id=actor_user_id, note=payload.note)


def select_assignment_workshop(session, order_id, code, scope):
    target = session.scalar(order_target_statement(order_id))
    for shop in assignment_workshops(session, target, workshop_scope(scope)):
        if shop['code'] == code:
            return shop
    raise DomainError('assignment_workshop_denied', '车间不属于此工序或未获授权', status_code=403)


def assignment_options(order_id, *, department_scope):
    with SessionLocal() as session:
        order = load_scoped_order(session, order_id, department_scope)
        target = session.scalar(order_target_statement(order_id))
        context, _ = order_context(session, order)
        operation = context['departments'][order.department_node_id]
        available = available_issue_quantity(session, order, context, operation) if operation in WORKSHOP_ASSIGNMENT_OPERATIONS else 0
        return {'workshops': assignment_workshops(session, target, workshop_scope(department_scope)),
                'available_quantity': str(max(available, 0))}


def prepare_assignment_issue(session, order, payload, context, scope):
    if payload.worker_id is not None or payload.process_id is not None or payload.document_type != 'normal':
        raise DomainError('assignment_metadata_owned', '工人和工艺由派工单确定，一级出料为普通单', status_code=400)
    if payload.assignment_id is None:
        return None, payload
    operation = context['departments'][order.department_node_id]
    if payload.direction != 'issue' or payload.quality_status != 'good' or operation not in WORKSHOP_ASSIGNMENT_OPERATIONS:
        raise DomainError('assignment_issue_denied', '派工仅用于所属工序任务的正常出料', status_code=403)
    assignment = load_assignment(session, payload.assignment_id, order)
    require_workshop(scope, assignment.workshop_code)
    target = session.get(DepartmentWorkOrder, payload.target_work_order_id) if payload.target_work_order_id else None
    target_code = context['departments'].get(target.department_node_id) if target else None
    if operation == 'grinding' and target_code == 'qc':
        payload = payload.model_copy(update={'document_type': 'piecework', 'worker_id': assignment.worker_id, 'process_id': assignment.process_id})
    return assignment, payload
