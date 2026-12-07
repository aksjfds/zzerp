"""External processing of received material, serialized by its parent plan."""

from domain import permissions as p
from domain.outsourcing import OUTSOURCE_PROCESS_BY_NODE_LABEL
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from database import SessionLocal
from modules.errors import DomainError
from modules.planning.current_records import require_effective, select_current
from modules.planning.handoffs import order_context
from modules.planning.persistence import (
    DepartmentWorkOrderMovement,
    OutsourceDispatch,
    OutsourceReturn,
    QcInspection,
    QcRepairCase,
    QcReworkEvent,
)
from modules.planning.queries import load_plan
from modules.planning.work_order_access import (
    load_scoped_order,
    require_execution_target,
    require_product_unfrozen,
)


def require_outsource_operator(department_scope):
    require_execution_target(department_scope, 'outsource')
    if department_scope != 'outsource':
        raise DomainError('outsource_operator_denied', '仅委外部门可登记外发和回料', status_code=403)


def lock_receipt(session, receipt_id):
    receipt = session.scalar(select_current(DepartmentWorkOrderMovement).where(DepartmentWorkOrderMovement.id == receipt_id))
    if receipt is None or receipt.direction != 'receipt':
        raise DomainError('outsource_receipt_missing', '请选择委外部门已登记的交接到料', status_code=404)
    order = load_scoped_order(session, receipt.work_order_id, 'outsource')
    plan = load_plan(session, order.production_plan_id, for_update=True)
    receipt = session.scalar(select_current(DepartmentWorkOrderMovement).where(
        DepartmentWorkOrderMovement.id == receipt_id).with_for_update())
    if receipt is None:
        raise DomainError('outsource_receipt_revoked', '此笔到料已撤回，请刷新', status_code=409)
    return receipt, plan


def check_retry(previous, expected):
    if any(getattr(previous, key) != value for key, value in expected.items()):
        raise DomainError('outsource_request_conflict', '提交标识已用于其他委外登记，请重新打开窗口', status_code=409)
    return {'id': previous.id}


def require_open_plan(plan):
    if plan.status not in {'confirmed', 'completed'}:
        raise DomainError('outsource_plan_closed', '仅已确认或已完成计划允许委外收尾；新外发仅限已确认计划', status_code=409)


def dispatch_outsource(payload, *, department_scope, actor_user_id):
    require_outsource_operator(department_scope)
    if not payload.vendor.strip():
        raise DomainError('outsource_vendor_required', '请填写加工厂商', path='vendor')
    values = payload.model_dump() | {'actor_user_id': actor_user_id}
    try:
        with SessionLocal.begin() as session:
            receipt, plan = lock_receipt(session, payload.receipt_id)
            previous = session.scalar(select(OutsourceDispatch).where(OutsourceDispatch.request_id == payload.request_id))
            if previous is not None:
                require_effective(previous)
                return check_retry(previous, values)
            require_open_plan(plan)
            if plan.status == 'completed':
                raise DomainError('completed_plan_warehouse_only', '计划已完成，不能再外发，只能转入仓库', status_code=409)
            order = load_scoped_order(session, receipt.work_order_id, 'outsource')
            require_product_unfrozen(session, order)
            context, _ = order_context(session, order)
            label = context['department_labels'][order.department_node_id]
            required_process = OUTSOURCE_PROCESS_BY_NODE_LABEL.get(label)
            if required_process is None:
                raise DomainError('outsource_process_required', '此工单的流程节点未设置外发工序，请联系工程部', path='process', status_code=409)
            if payload.process != required_process:
                raise DomainError('outsource_process_mismatch', f'{label}工序只能开对应工艺的外发单', path='process', status_code=409)
            dispatched = session.scalar(select_current(func.coalesce(func.sum(OutsourceDispatch.quantity), 0)).where(
                OutsourceDispatch.receipt_id == receipt.id))
            if payload.quantity > receipt.quantity - int(dispatched):
                raise DomainError('outsource_dispatch_exceeded', '外发数量不能超过此笔到料尚未外发的数量', path='quantity')
            row = OutsourceDispatch(**values)
            session.add(row)
            session.flush()
            return {'id': row.id}
    except IntegrityError as exc:
        raise DomainError('outsource_dispatch_conflict', '外发数量或提交标识冲突，请刷新后重试', status_code=409) from exc


def return_outsource(dispatch_id, payload, *, department_scope, actor_user_id, permissions):
    require_outsource_operator(department_scope)
    values = payload.model_dump() | {'dispatch_id': dispatch_id, 'actor_user_id': actor_user_id}
    try:
        with SessionLocal.begin() as session:
            dispatch = session.scalar(select_current(OutsourceDispatch).where(OutsourceDispatch.id == dispatch_id))
            if dispatch is None:
                raise DomainError('outsource_dispatch_missing', '外发记录不存在', status_code=404)
            _, plan = (lock_rework_receipt(session, dispatch.rework_receipt_id) if dispatch.rework_receipt_id is not None
                else lock_receipt(session, dispatch.receipt_id))
            dispatch = session.scalar(select_current(OutsourceDispatch).where(
                OutsourceDispatch.id == dispatch_id).with_for_update())
            if dispatch is None:
                raise DomainError('outsource_dispatch_revoked', '外发已撤回，请刷新', status_code=409)
            p.require_grant(permissions, p.OUTSOURCE_REPAIR_RECEIVE if dispatch.rework_receipt_id else p.OUTSOURCE_RETURN)
            previous = session.scalar(select(OutsourceReturn).where(OutsourceReturn.request_id == payload.request_id))
            if previous is not None:
                require_effective(previous)
                return check_retry(previous, values)
            require_open_plan(plan)
            returned = session.scalar(select_current(func.coalesce(func.sum(OutsourceReturn.quantity), 0)).where(
                OutsourceReturn.dispatch_id == dispatch.id))
            if payload.quantity > dispatch.quantity - int(returned):
                raise DomainError('outsource_return_exceeded', '回料数量不能超过此外发单尚未回料的数量', path='quantity')
            row = OutsourceReturn(**values)
            session.add(row)
            session.flush()
            return {'id': row.id}
    except IntegrityError as exc:
        raise DomainError('outsource_return_conflict', '回料数量或提交标识冲突，请刷新后重试', status_code=409) from exc


def lock_rework_receipt(session, receipt_id):
    receipt = session.scalar(select_current(QcReworkEvent).where(QcReworkEvent.id == receipt_id, QcReworkEvent.action == 'receive'))
    if receipt is None:
        raise DomainError('outsource_rework_missing', '请先接收有效的委外返修票', status_code=409)
    ticket = session.get(QcRepairCase, receipt.ticket_id)
    inspection = session.scalar(select_current(QcInspection).where(QcInspection.id == ticket.inspection_id))
    if inspection is None or inspection.repair_department_code != 'outsource':
        raise DomainError('outsource_rework_denied', '此返修不属于委外部', status_code=403)
    order = load_scoped_order(session, inspection.work_order_id, None)
    plan = load_plan(session, order.production_plan_id, for_update=True)
    receipt = session.scalar(select_current(QcReworkEvent).where(QcReworkEvent.id == receipt_id).with_for_update())
    if receipt is None:
        raise DomainError('outsource_rework_revoked', '返修接收已撤回，请刷新', status_code=409)
    return receipt, plan


def rework_processing_totals(session, receipt_id):
    sent = session.scalar(select_current(func.coalesce(func.sum(OutsourceDispatch.quantity), 0)).where(
        OutsourceDispatch.rework_receipt_id == receipt_id))
    returned = session.scalar(select_current(func.coalesce(func.sum(OutsourceReturn.quantity), 0)).join(
        OutsourceDispatch, OutsourceDispatch.id == OutsourceReturn.dispatch_id).where(OutsourceDispatch.rework_receipt_id == receipt_id))
    return int(sent), int(returned)


def require_rework_vendor_return(session, ticket_id, quantity, *, cleanup=False):
    receipt = session.scalar(select_current(QcReworkEvent).where(QcReworkEvent.ticket_id == ticket_id, QcReworkEvent.action == 'receive'))
    sent, returned = rework_processing_totals(session, receipt.id) if receipt is not None else (None, None)
    if receipt is None or (sent != returned if cleanup else (sent, returned) != (quantity, quantity)):
        raise DomainError('outsource_rework_pending', '请先完成返修退货和厂商回料登记', status_code=409)
