"""One-way withdrawal metadata, preserving all original business evidence."""

from domain import permissions as p
from domain.time import utc_now
from sqlalchemy import select

from database import SessionLocal
from modules.errors import DomainError
from domain.production_operations import operating_department
from modules.planning.current_records import OPERATION_MODELS, select_current
from modules.planning.handoff_lifecycle import revoke_handoff_operation
from modules.planning.handoff_reservations import pending_assignment_quantities, pending_movements
from modules.planning.persistence import (
    DepartmentHandoffTicket,
    DepartmentWorkOrderMovement,
    WorkshopAssignment,
    OutsourceDispatch,
    OutsourceReturn,
    PurchaseOrder,
    PurchaseReceipt,
    QcInspection,
    QcReceipt,
    QcRepairCase,
    QcReworkEvent,
    WarehouseAllocation,
    WarehouseLot,
)
from modules.planning.queries import load_plan
from modules.planning.warehouse_stock import (
    has_stock_commitments,
    stock_commitment_lots,
)
from modules.planning.work_order_access import load_scoped_order, require_execution_target, require_workshop

DIRECT_REVOCATION_DEPENDENCIES = {
    'qc_receipt': (WorkshopAssignment.qc_receipt_id, '已有QC派工，请先撤回派工与质检'),
    'qc_assignment': (QcInspection.assignment_id, '派工已质检，请先撤回质检'),
    'assignment': (DepartmentWorkOrderMovement.assignment_id, '派工已有出料，请先撤回派工的后续出料'),
    'purchase': (PurchaseReceipt.purchase_order_id, '采购已登记到料，请先撤回采购到料'),
    'outsource': (OutsourceReturn.dispatch_id, '已登记厂商回料，请先撤回回料'),
}


def operation_source(session, kind, row):
    if kind in {'qc_receipt', 'qc_assignment', 'assignment'}:
        return row.work_order_id, None
    if kind in {'frozen_receipt', 'cleanup_receipt'}:
        if (row.cleanup_handoff_id if kind == 'cleanup_receipt' else row.frozen_issue_id) is None:
            raise DomainError('operation_missing', '冻结转仓到料不存在', status_code=404)
        return row.warehouse_order_id, 'warehouse'
    if kind in {'movement', 'inspection'}:
        return row.work_order_id, None
    if kind == 'purchase':
        return row.work_order_id, 'warehouse'
    if kind == 'purchase_receipt':
        purchase = session.get(PurchaseOrder, row.purchase_order_id)
        return purchase.work_order_id, 'warehouse'
    if kind == 'warehouse':
        return row.target_order_id, 'warehouse'
    if kind == 'rework':
        ticket = session.get(QcRepairCase, row.ticket_id)
        inspection = session.get(QcInspection, ticket.inspection_id)
        return inspection.work_order_id, operating_department(inspection.repair_department_code)
    dispatch = session.get(OutsourceDispatch, row.dispatch_id) if kind == 'outsource_return' else row
    if dispatch.rework_receipt_id is not None:
        receipt = session.get(QcReworkEvent, dispatch.rework_receipt_id)
        ticket = session.get(QcRepairCase, receipt.ticket_id)
        inspection = session.get(QcInspection, ticket.inspection_id)
        return inspection.work_order_id, 'outsource'
    receipt = session.get(DepartmentWorkOrderMovement, dispatch.receipt_id)
    return receipt.work_order_id, 'outsource'


def exists(session, model, *conditions):
    return session.scalar(select_current(model.id).where(*conditions).limit(1)) is not None


def reject_dependency(found, message):
    if found:
        raise DomainError('operation_has_followup', message, status_code=409)


def check_order_issues(session, order_id):
    reject_dependency(exists(session, DepartmentWorkOrderMovement,
        DepartmentWorkOrderMovement.work_order_id == order_id, DepartmentWorkOrderMovement.direction == 'issue'),
        '此工单已有出料，请先撤回工单的后续出料')


def movement_revocation_blockers(session, rows, *, lock_lots=False):
    """Resolve the same dependency checks for a page of ledger movements."""
    movement, ticket, lot = DepartmentWorkOrderMovement, DepartmentHandoffTicket, WarehouseLot
    issues = {row.id: row for row in rows if row.direction == 'issue' and row.revoked_at is None}
    receipts = {row.id: row for row in rows if row.direction == 'receipt' and row.revoked_at is None}
    result = dict.fromkeys(issues | receipts)

    def block(ids, message):
        for operation_id in ids:
            if result[operation_id] is None:
                result[operation_id] = message

    if issues:
        documents = select(ticket.id, ticket.issue_movement_id.label('issue_id')).where(ticket.issue_movement_id.in_(issues)).subquery()
        for model, column, message in (
            (lot, lot.cleanup_handoff_id, '仓库已接收，请先撤回仓库入库'),
            (QcReceipt, QcReceipt.handoff_id, 'QC已到料，请先撤回QC派工及到料'),
        ):
            block(session.scalars(select_current(documents.c.issue_id, model.id).select_from(model)
                .join(documents, documents.c.id == column).distinct()), message)
        frozen = {row.id for row in issues.values() if row.freeze_to_warehouse}
        if frozen:
            block(session.scalars(select_current(lot.frozen_issue_id).where(lot.frozen_issue_id.in_(frozen))),
                  '仓库已登记转仓到料，请先由仓库撤回')
        for model, column in ((movement, movement.ticket_id), (QcInspection, QcInspection.source_ticket_id)):
            block(session.scalars(select_current(documents.c.issue_id, model.id).select_from(model)
                .join(documents, documents.c.id == column).distinct()), '下游已登记到料或质检，请先由下游撤回')

    if receipts:
        by_order = {}
        for row in receipts.values():
            by_order.setdefault(row.work_order_id, []).append(row.id)
        for model, conditions, message in (
            (WorkshopAssignment, (), '此工单已有派工，请先撤回派工及其后续出料'),
            (movement, (movement.direction == 'issue',), '此工单已有出料，请先撤回工单的后续出料'),
        ):
            order_ids = session.scalars(select_current(model.work_order_id)
                .where(model.work_order_id.in_(by_order), *conditions).distinct())
            block((operation_id for order_id in order_ids for operation_id in by_order[order_id]), message)
        block((operation_id for document in pending_movements(session, set(by_order))
               for operation_id in by_order[document.work_order_id]), '工单存在待确认出料票，请先取消或处理交接')
        block(session.scalars(select_current(OutsourceDispatch.receipt_id).where(OutsourceDispatch.receipt_id.in_(receipts)).distinct()),
              '此笔到料已外发，请先撤回外发')
        remaining = {receipt_id for receipt_id in receipts if result[receipt_id] is None}
        statement = select(lot.id, lot.receipt_movement_id).where(lot.receipt_movement_id.in_(remaining)).order_by(lot.id)
        if lock_lots:
            statement = statement.with_for_update()
        lots = dict(session.execute(statement).all()) if remaining else {}
        if lots:
            block((lots[lot_id] for lot_id in session.scalars(stock_commitment_lots(lots).distinct())),
                  '库存已存在待出交接票或销售出库，不能撤回入库')
            allocated = session.scalars(select_current(WarehouseAllocation.lot_id)
                .where(WarehouseAllocation.lot_id.in_(lots)).distinct())
            block((lots[lot_id] for lot_id in allocated), '此批仓库物料已出料，请先撤回仓库出料')
    return result


def ledger_revocation_blockers(session, records):
    blockers = {('movement', row_id): blocker for row_id, blocker in
        movement_revocation_blockers(session, records['movement'].values()).items()}
    for kind, (source_id, message) in DIRECT_REVOCATION_DEPENDENCIES.items():
        ids = {row.id for row in records[kind].values() if row.revoked_at is None}
        if not ids:
            continue
        dependent = set(session.scalars(select_current(source_id).where(source_id.in_(ids)).distinct()))
        blockers.update({(kind, row_id): message if row_id in dependent else None for row_id in ids})
    pending = pending_assignment_quantities(session, [row for row in records['assignment'].values() if row.revoked_at is None])
    for assignment_id in pending:
        blockers['assignment', assignment_id] = '派工存在待确认出料票，请先取消或处理交接'
    return blockers


def check_dependencies(session, kind, row, order, *, lock_lots=True):
    if kind == 'movement':
        blocker = movement_revocation_blockers(session, (row,), lock_lots=lock_lots)[row.id]
        reject_dependency(blocker is not None, blocker)
        return
    if kind == 'assignment':
        reject_dependency(bool(pending_assignment_quantities(session, [row])), '派工存在待确认出料票，请先取消或处理交接')
    if kind in DIRECT_REVOCATION_DEPENDENCIES:
        source_id, message = DIRECT_REVOCATION_DEPENDENCIES[kind]
        found = session.scalar(select_current(source_id).where(source_id == row.id).limit(1)) is not None
        reject_dependency(found, message)
        return
    if kind in {'cleanup_receipt', 'frozen_receipt'}:
        if lock_lots:
            session.scalar(select(WarehouseLot.id).where(WarehouseLot.id == row.id).with_for_update())
        reject_dependency(has_stock_commitments(session, {row.id}), '库存已存在待出交接或销售，请先处理后续操作')
        reject_dependency(exists(session, WarehouseAllocation, WarehouseAllocation.lot_id == row.id), '库存已出料，请先撤回后续出料')
        return
    if kind in {'warehouse', 'rework'}:
        field = DepartmentHandoffTicket.warehouse_pick_id if kind == 'warehouse' else DepartmentHandoffTicket.rework_event_id
        documents = select(DepartmentHandoffTicket.id).where(field == row.id)
        reject_dependency(exists(session, WarehouseLot, WarehouseLot.cleanup_handoff_id.in_(documents)), '仓库已接收，请先撤回仓库入库')
        reject_dependency(exists(session, QcReceipt, QcReceipt.handoff_id.in_(documents)), 'QC已到料，请先撤回QC派工及到料')
    if kind == 'purchase_receipt':
        statement = select(WarehouseLot).where(WarehouseLot.purchase_receipt_id == row.id).order_by(WarehouseLot.id)
        if lock_lots:
            statement = statement.with_for_update()
        lot_ids = {lot.id for lot in session.scalars(statement)}
        reject_dependency(has_stock_commitments(session, lot_ids), '采购到货已被交接票占用，请先处理后续交接')
        reject_dependency(session.scalar(select_current(WarehouseAllocation.id).where(WarehouseAllocation.lot_id.in_(lot_ids)).limit(1)) is not None, '采购到料已出料，请先撤回相关出料')
    elif kind == 'inspection':
        documents = select(DepartmentHandoffTicket.id).where(DepartmentHandoffTicket.repair_case_id.in_(
            select(QcRepairCase.id).where(QcRepairCase.inspection_id == row.id)))
        reject_dependency(exists(session, WarehouseLot, WarehouseLot.cleanup_handoff_id.in_(documents)), '返修料已入仓，请先撤回入库')
        check_order_issues(session, order.id)
        tickets = select(QcRepairCase.id).where(QcRepairCase.inspection_id == row.id)
        reject_dependency(exists(session, QcReworkEvent, QcReworkEvent.ticket_id.in_(tickets)), '返修已接收，请先撤回后续返修操作')
    elif kind == 'rework':
        if row.action == 'return':
            reject_dependency(exists(session, QcInspection, QcInspection.source_return_id == row.id), 'QC已复检，请先撤回复检')
        else:
            reject_dependency(exists(session, OutsourceDispatch, OutsourceDispatch.rework_receipt_id == row.id), '返修已退货厂商，请先撤回厂商退货')
            reject_dependency(exists(session, QcReworkEvent, QcReworkEvent.ticket_id == row.ticket_id,
                QcReworkEvent.action == 'return'), '返修已回交QC，请先撤回回交')
    elif kind == 'warehouse':
        reject_dependency(exists(session, DepartmentWorkOrderMovement, DepartmentWorkOrderMovement.warehouse_pick_id == row.id)
            or exists(session, QcInspection, QcInspection.source_pick_id == row.id), '下游已接收或质检，请先由下游撤回')
    elif kind == 'outsource_return':
        dispatch = session.get(OutsourceDispatch, row.dispatch_id)
        if dispatch.rework_receipt_id is not None:
            receipt = session.get(QcReworkEvent, dispatch.rework_receipt_id)
            reject_dependency(exists(session, QcReworkEvent, QcReworkEvent.ticket_id == receipt.ticket_id,
                QcReworkEvent.action == 'return'), '返修已回交QC，请先撤回回交QC')
        else:
            check_order_issues(session, order.id)


def revocation_blocker(session, kind, row, order, *, department_scope, plan_status, blockers):
    if department_scope is None:
        return '业务账号只读，不能撤回'
    if kind == 'inspection' and department_scope != 'qc':
        return '质检记录仅QC可撤回'
    if kind == 'movement' and row.quality_status == 'scrap' and department_scope != 'qc':
        return '报废出料仅QC可撤回'
    if row.revoked_at is not None:
        return '操作已撤回'
    if kind in {'purchase', 'purchase_receipt'} and department_scope != 'warehouse':
        return '采购业务仅仓库可撤回'
    if kind in {'frozen_receipt', 'cleanup_receipt'} and department_scope != 'warehouse':
        return '冻结转仓到料仅仓库可撤回'
    if kind in {'movement', 'rework'} and department_scope in {'purchase', 'finished'}:
        return '外购及成品入库由仓库负责'
    if plan_status not in {'confirmed', 'completed'}:
        return '仅已确认或已完成计划允许撤回操作'
    if (kind, row.id) in blockers:
        return blockers[kind, row.id]
    try:
        check_dependencies(session, kind, row, order, lock_lots=False)
    except DomainError as error:
        if error.code != 'operation_has_followup':
            raise
        return error.message
    return None


def require_revocation_scope(session, kind, row, scope):
    if kind in {'assignment', 'qc_assignment'}:
        require_workshop(scope, row.workshop_code)
    elif kind in {'movement', 'inspection'} and row.assignment_id is not None:
        require_workshop(scope, session.get(WorkshopAssignment, row.assignment_id).workshop_code)
    if kind == 'rework':
        repair = session.get(QcRepairCase, row.ticket_id)
        require_execution_target(scope, session.get(QcInspection, repair.inspection_id).repair_department_code)
    elif kind in {'outsource', 'outsource_return'}:
        require_execution_target(scope, 'outsource')
    elif kind in {'purchase', 'purchase_receipt'}:
        require_execution_target(scope, 'purchase')
    elif kind == 'warehouse':
        operation = session.scalar(select(DepartmentHandoffTicket.department_code).where(DepartmentHandoffTicket.warehouse_pick_id == row.id))
        require_execution_target(scope, operation)
    elif kind in {'cleanup_receipt', 'frozen_receipt'}:
        require_execution_target(scope, 'warehouse')


def revoke_operation(kind, operation_id, payload, *, department_scope, actor_user_id, permissions):
    if department_scope is None:
        raise DomainError('revoke_operator_required', '仅所属部门可撤回本部门操作，业务账号只读', status_code=403)
    if not payload.reason.strip():
        raise DomainError('revoke_reason_required', '请填写撤回原因', path='reason')
    if kind == 'manual_stock':
        p.require_grant(permissions, p.REVOKE_PERMISSIONS[kind])
        return revoke_manual_stock(operation_id, payload, department_scope, actor_user_id)
    model = OPERATION_MODELS[kind]
    with SessionLocal.begin() as session:
        row = session.get(model, operation_id)
        if row is None or (kind in {'assignment', 'qc_assignment'} and (row.qc_receipt_id is not None) != (kind == 'qc_assignment')):
            raise DomainError('operation_missing', '操作记录不存在', status_code=404)
        p.require_grant(permissions, p.REVOKE_PERMISSIONS[row.direction if kind == 'movement' else kind])
        order_id, required_department = operation_source(session, kind, row)
        order = load_scoped_order(session, order_id, None if required_department else department_scope)
        if required_department is not None and department_scope != required_department:
            raise DomainError('revoke_department_denied', '只能撤回本部门操作', status_code=403)
        require_revocation_scope(session, kind, row, department_scope)
        plan = load_plan(session, order.production_plan_id, for_update=True)
        row = session.scalar(select(model).where(model.id == operation_id).with_for_update()
            .execution_options(populate_existing=True))
        if row.revoked_at is not None:
            return {'id': row.id}
        if plan.status not in {'confirmed', 'completed'}:
            raise DomainError('revoke_plan_closed', '仅已确认或已完成计划允许撤回操作', status_code=409)
        check_dependencies(session, kind, row, order)
        revoke_handoff_operation(session, kind, row)
        row.revoked_at, row.revoked_by, row.revoke_reason = utc_now(), actor_user_id, payload.reason
        session.flush()
        return {'id': row.id}


def manual_stock_blocker(session, row, department_scope):
    if department_scope != 'warehouse':
        return '仅仓库可撤回'
    if row.warehouse_order_id is not None:
        return '有来源库存请撤回对应到料或报废出料'
    if row.revoked_at is not None:
        return '操作已撤回'
    if has_stock_commitments(session, {row.id}):
        return '库存已存在待出交接票或销售出库，不能撤回入库'
    if session.scalar(select_current(WarehouseAllocation.id).where(WarehouseAllocation.lot_id == row.id).limit(1)) is not None:
        return '此批库存已出料，请先撤回仓库出料'
    return None


def revoke_manual_stock(operation_id, payload, department_scope, actor_user_id):
    require_execution_target(department_scope, 'warehouse')
    if department_scope != 'warehouse':
        raise DomainError('warehouse_manual_denied', '仅仓库可撤回无来源入库', status_code=403)
    with SessionLocal.begin() as session:
        row = session.scalar(select(WarehouseLot).where(WarehouseLot.id == operation_id).with_for_update())
        if row is None:
            raise DomainError('operation_missing', '入库记录不存在', status_code=404)
        if row.warehouse_order_id is not None:
            raise DomainError('warehouse_manual_denied', '有来源库存请撤回对应到料或报废出料', status_code=403)
        if row.revoked_at is not None:
            return {'id': row.id}
        blocker = manual_stock_blocker(session, row, department_scope)
        if blocker:
            raise DomainError('operation_has_followup', blocker, status_code=409)
        row.revoked_at, row.revoked_by, row.revoke_reason = utc_now(), actor_user_id, payload.reason
        session.flush()
        return {'id': row.id}
