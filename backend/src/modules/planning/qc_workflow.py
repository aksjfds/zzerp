"""QC receipt and allocation to authorized inspection staff."""

from database import SessionLocal
from domain.production_scope import workshop_scope
from domain.time import business_iso
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from modules.errors import DomainError
from modules.planning.current_records import require_effective, select_current
from modules.planning.handoff_lifecycle import (
    find_handoff,
    handoff_number,
    receive_handoff,
    require_receivable,
)
from modules.planning.persistence import (
    DepartmentHandoffTicket,
    DepartmentWorkOrder,
    DepartmentWorkOrderMovement,
    ProductionPlan,
    WorkshopAssignment,
    QcInspection,
    QcReceipt,
)
from modules.planning.plan_design import material_labels, order_target_filter
from modules.planning.workshop_assignments import new_assignment, select_assignment_workshop
from modules.planning.queries import load_plan
from modules.planning.work_order_access import load_scoped_order


def require_qc(scope, *, writing=True):
    if scope != 'qc' and (writing or scope is not None):
        raise DomainError('qc_scope', '仅QC部门可操作，业务账号只读', status_code=403)


def source_values(document):
    if document.kind == 'warehouse':
        return 'warehouse', document.warehouse_pick_id
    if document.kind == 'rework':
        return 'return', document.rework_event_id
    return 'handoff', document.id


def lock_qc_order(session, order_id, department_scope):
    order = load_scoped_order(session, order_id, department_scope)
    if load_plan(session, order.production_plan_id, for_update=True).status not in {'confirmed', 'completed'}:
        raise DomainError('qc_plan_closed', '仅已确认或已完成计划允许QC到料及派工收尾', status_code=409)
    return load_scoped_order(session, order_id, department_scope)


def receive_material(handoff_id, payload, *, department_scope, actor_user_id):
    require_qc(department_scope)
    try:
        with SessionLocal.begin() as session:
            document = find_handoff(session, 'id', handoff_id, lock=False)
            if document.target_department_code != 'qc' or document.target_work_order_id is None:
                raise DomainError('qc_receipt_source', '交接单不是发给QC的来料', status_code=403)
            order = lock_qc_order(session, document.target_work_order_id, department_scope)
            document = find_handoff(session, 'id', handoff_id)
            if document.target_department_code != 'qc' or document.target_work_order_id != order.id:
                raise DomainError('qc_receipt_source_changed', '交接目标已变化，请刷新', status_code=409)
            old = session.scalar(select(QcReceipt).where(QcReceipt.request_id == payload.request_id))
            if old is not None:
                require_effective(old)
                if (old.handoff_id, old.quantity, old.note, old.actor_user_id) != (handoff_id, payload.quantity, payload.note, actor_user_id):
                    raise DomainError('qc_receipt_retry', '提交标识已用于其他到料', status_code=409)
                return {'id': old.id}
            require_receivable(document)
            if payload.quantity > document.quantity or (payload.quantity < document.quantity and not payload.note.strip()):
                raise DomainError('qc_receipt_quantity', '到料不能超过票面，少到料必须填写备注')
            row = QcReceipt(handoff_id=handoff_id, work_order_id=order.id, quantity=payload.quantity,
                request_id=payload.request_id, note=payload.note, actor_user_id=actor_user_id)
            session.add(row)
            session.flush()
            receive_handoff(session, 'id', handoff_id, actor_user_id)
            session.flush()
            return {'id': row.id}
    except IntegrityError as error:
        raise DomainError('receive_material_conflict', 'QC到料记录冲突，请刷新后重试', status_code=409) from error


def assign_material(receipt_id, payload, *, department_scope, actor_user_id):
    require_qc(department_scope)
    try:
        with SessionLocal.begin() as session:
            receipt = session.get(QcReceipt, receipt_id)
            if receipt is None:
                raise DomainError('qc_receipt_missing', 'QC到料不存在', status_code=404)
            lock_qc_order(session, receipt.work_order_id, department_scope)
            select_assignment_workshop(session, receipt.work_order_id, payload.workshop_code, department_scope)
            session.refresh(receipt)
            require_effective(receipt)
            old = session.scalar(select(WorkshopAssignment).where(WorkshopAssignment.request_id == payload.request_id))
            if old is not None:
                require_effective(old)
                if (old.qc_receipt_id, old.workshop_code, old.worker_id, old.process_id, old.quantity, old.note, old.actor_user_id) != (receipt_id, payload.workshop_code, payload.worker_id, payload.process_id, payload.quantity, payload.note, actor_user_id):
                    raise DomainError('qc_assignment_retry', '提交标识已用于其他派工', status_code=409)
                return {'id': old.id}
            allocated = session.scalar(select_current(func.coalesce(func.sum(WorkshopAssignment.quantity), 0)).where(WorkshopAssignment.qc_receipt_id == receipt_id))
            if payload.quantity > receipt.quantity - allocated:
                raise DomainError('qc_assignment_quantity', '派工数量超过此笔到料的未派数量')
            row = new_assignment(session, receipt.work_order_id, payload, actor_user_id, receipt_id=receipt_id)
            session.add(row)
            session.flush()
            return {'id': row.id}
    except IntegrityError as error:
        raise DomainError('assign_material_conflict', 'QC派工记录冲突，请刷新后重试', status_code=409) from error


def receipt_rows(page, page_size, *, department_scope):
    require_qc(department_scope, writing=False)
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        query = select_current(QcReceipt, DepartmentHandoffTicket, ProductionPlan).select_from(QcReceipt).join(
            DepartmentHandoffTicket, DepartmentHandoffTicket.id == QcReceipt.handoff_id).join(
            DepartmentWorkOrder, DepartmentWorkOrder.id == QcReceipt.work_order_id).join(
            ProductionPlan, ProductionPlan.id == DepartmentWorkOrder.production_plan_id).where(order_target_filter(QcReceipt.work_order_id, department_scope))
        total = session.scalar(select_current(func.count()).select_from(query.subquery())) or 0
        rows = session.execute(query.order_by(QcReceipt.id.desc()).offset((page-1)*page_size).limit(page_size)).all()
        return serialize_receipts(session, rows, department_scope), total


def serialize_receipts(session, rows, department_scope=None):
    if not rows:
        return []
    labels = material_labels(session, {r.work_order_id for r, _, _ in rows})
    issue_ids = {document.issue_movement_id for _, document, _ in rows if document.issue_movement_id is not None}
    movement = DepartmentWorkOrderMovement
    issues = {issue.id: issue for issue in session.execute(select(movement.id, movement.document_type, movement.worker_name)
        .where(movement.id.in_(issue_ids)))} if issue_ids else {}
    assignments = list(session.scalars(select_current(WorkshopAssignment).where(WorkshopAssignment.qc_receipt_id.in_({r.id for r, _, _ in rows})).order_by(WorkshopAssignment.id)))
    inspected = set(session.scalars(select_current(QcInspection.assignment_id).where(QcInspection.assignment_id.in_({a.id for a in assignments}))))
    allowed = workshop_scope(department_scope)
    allocations = {}
    for assignment in assignments:
        allocations.setdefault(assignment.qc_receipt_id, []).append(assignment)
    result = []
    for receipt, document, plan in rows:
        source_kind, source_id = source_values(document)
        issue = issues[document.issue_movement_id] if document.issue_movement_id is not None else None
        allocated = allocations.get(receipt.id, ())
        children = [{'id': a.id, 'worker_name': a.worker_name, 'process_name': a.process_name, 'workshop_code': a.workshop_code,
                     'quantity': a.quantity, 'inspected': a.id in inspected, 'created_at': business_iso(a.created_at), 'note': a.note}
                    for a in allocated if allowed is None or a.workshop_code in allowed]
        result.append(labels[receipt.work_order_id] | {'id': receipt.id, 'work_order_id': receipt.work_order_id,
            'handoff_no': handoff_number(document.id), 'plan_no': plan.plan_no, 'plan_status': plan.status,
            'document_type': issue.document_type if issue else 'normal', 'worker_name': issue.worker_name if issue else '',
            'quantity': receipt.quantity, 'available_quantity': receipt.quantity - sum(a.quantity for a in allocated),
            'source_kind': source_kind, 'source_id': source_id, 'assignments': children, 'created_at': business_iso(receipt.created_at)})
    return result
