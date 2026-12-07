"""Vendor rework of accepted QC repair tickets, without batch allocation."""

from database import SessionLocal
from domain.warehouse import material_stock_key
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from modules.errors import DomainError
from modules.identity.read_api import usernames_by_ids
from modules.planning.current_records import require_effective, select_current
from modules.planning.outsourcing_commands import (
    check_retry,
    lock_rework_receipt,
    require_open_plan,
    require_outsource_operator,
    rework_processing_totals,
)
from modules.planning.outsourcing_queries import event_row
from modules.planning.persistence import (
    DepartmentWorkOrder,
    DepartmentWorkOrderMovement,
    OutsourceDispatch,
    OutsourceReturn,
    ProductionPlanItem,
    QcInspection,
    QcRepairCase,
    QcReworkEvent,
)
from modules.planning.plan_design import handoff_contexts, item_key
from modules.planning.quality_queries import order_labels
from modules.planning.work_order_access import require_product_unfrozen


def received_rework(session, ticket_id):
    receipt = session.scalar(select_current(QcReworkEvent).where(
        QcReworkEvent.ticket_id == ticket_id, QcReworkEvent.action == 'receive'))
    if receipt is None:
        raise DomainError('outsource_rework_not_received', '请先接收返修票', status_code=409)
    return receipt


def original_vendors(session, inspection):
    root, visited = inspection, set()
    while root.source_return_id is not None:
        if root.id in visited:
            raise DomainError('qc_lineage_invalid', '质检来源存在循环', status_code=409)
        visited.add(root.id)
        event = session.get(QcReworkEvent, root.source_return_id)
        ticket = session.get(QcRepairCase, event.ticket_id)
        root = session.get(QcInspection, ticket.inspection_id)
    order = session.get(DepartmentWorkOrder, root.work_order_id)
    version = session.get(ProductionPlanItem, item_key(order)).version
    processed = select_current(OutsourceReturn.id).where(OutsourceReturn.dispatch_id == OutsourceDispatch.id,
        OutsourceReturn.created_at <= root.created_at).exists()
    rows = session.execute(select_current(OutsourceDispatch, DepartmentWorkOrderMovement, DepartmentWorkOrder)
        .join(DepartmentWorkOrderMovement, DepartmentWorkOrderMovement.id == OutsourceDispatch.receipt_id)
        .join(DepartmentWorkOrder, DepartmentWorkOrder.id == DepartmentWorkOrderMovement.work_order_id)
        .join(ProductionPlanItem, (ProductionPlanItem.production_plan_id == DepartmentWorkOrder.production_plan_id)
            & (ProductionPlanItem.plan_item_id == DepartmentWorkOrder.plan_item_id))
        .where(DepartmentWorkOrder.product_id == order.product_id, ProductionPlanItem.version == version, processed)).all()
    contexts = handoff_contexts(session, {item_key(order)} | {item_key(source) for _, _, source in rows})
    key = material_stock_key(contexts[item_key(order)], order.material_node_id)
    choices = {(dispatch.process, dispatch.vendor) for dispatch, receipt, source in rows
        if material_stock_key(contexts[item_key(source)], receipt.input_material_node_id) == key}
    return [{'process': process, 'vendor': vendor} for process, vendor in sorted(choices)]


def rework_outsource_info(ticket_id, *, department_scope):
    if department_scope not in {None, 'outsource'}:
        raise DomainError('outsource_view_denied', '仅委外部门或业务可查看返修退货', status_code=403)
    with SessionLocal() as session:
        receipt = received_rework(session, ticket_id)
        receipt, plan = lock_rework_receipt(session, receipt.id)
        ticket = session.get(QcRepairCase, ticket_id)
        inspection = session.get(QcInspection, ticket.inspection_id)
        label = order_labels(session, {inspection.work_order_id})[inspection.work_order_id]
        dispatches = list(session.scalars(select_current(OutsourceDispatch).where(
            OutsourceDispatch.rework_receipt_id == receipt.id).order_by(OutsourceDispatch.id)))
        returns = list(session.scalars(select_current(OutsourceReturn).where(
            OutsourceReturn.dispatch_id.in_({row.id for row in dispatches})).order_by(OutsourceReturn.id)))
        users = usernames_by_ids(session, {row.actor_user_id for row in dispatches + returns})
        by_dispatch = {}
        for row in returns:
            by_dispatch.setdefault(row.dispatch_id, []).append(event_row(row, users))
        sent, returned = rework_processing_totals(session, receipt.id)
        return {'ticket_id': ticket_id, 'quantity': str(receipt.quantity), 'dispatched_quantity': str(sent),
            'returned_quantity': str(returned), 'vendors': original_vendors(session, inspection),
            'version_value': label['version_value'], 'plan_status': plan.status, 'product': label['product'], 'material': label['material'],
            'plan_no': label['plan_no'], 'dispatches': [event_row(row, users) | {'vendor': row.vendor,
                'process': row.process, 'returns': by_dispatch.get(row.id, []),
                'returned_quantity': str(sum(int(event['quantity']) for event in by_dispatch.get(row.id, [])))} for row in dispatches]}


def dispatch_rework_outsource(ticket_id, payload, *, department_scope, actor_user_id):
    require_outsource_operator(department_scope)
    try:
        with SessionLocal.begin() as session:
            receipt = received_rework(session, ticket_id)
            receipt, plan = lock_rework_receipt(session, receipt.id)
            values = payload.model_dump() | {'receipt_id': None, 'rework_receipt_id': receipt.id, 'actor_user_id': actor_user_id}
            previous = session.scalar(select(OutsourceDispatch).where(OutsourceDispatch.request_id == payload.request_id))
            if previous is not None:
                require_effective(previous)
                return check_retry(previous, values)
            require_open_plan(plan)
            if plan.status == 'completed':
                raise DomainError('completed_plan_warehouse_only', '计划已完成，不能再外发，只能转入仓库', status_code=409)
            ticket = session.get(QcRepairCase, ticket_id)
            inspection = session.get(QcInspection, ticket.inspection_id)
            require_product_unfrozen(session, session.get(DepartmentWorkOrder, inspection.work_order_id))
            if {'vendor': payload.vendor, 'process': payload.process} not in original_vendors(session, inspection):
                raise DomainError('outsource_original_vendor_required', '只能退回此产品物料已有加工记录的原厂商和原工艺', status_code=409)
            if session.scalar(select_current(QcReworkEvent.id).where(QcReworkEvent.ticket_id == ticket_id, QcReworkEvent.action == 'return')):
                raise DomainError('outsource_rework_closed', '返修已回交QC', status_code=409)
            sent, _ = rework_processing_totals(session, receipt.id)
            if payload.quantity > receipt.quantity - sent:
                raise DomainError('outsource_rework_exceeded', '退货数量不能超过已接收返修尚未退货的数量', path='quantity')
            row = OutsourceDispatch(**values)
            session.add(row)
            session.flush()
            return {'id': row.id}
    except IntegrityError as exc:
        raise DomainError('outsource_rework_conflict', '返修退货提交冲突，请刷新后重试', status_code=409) from exc
