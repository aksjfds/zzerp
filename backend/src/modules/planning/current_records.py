"""Explicit effective-record queries; audit and UUID lookups use plain select."""

from sqlalchemy import select
from sqlalchemy.orm import with_loader_criteria

from modules.errors import DomainError
from modules.planning.persistence import (
    DepartmentHandoffTicket,
    DepartmentWorkOrderMovement,
    GrindingAssignment,
    OutsourceDispatch,
    OutsourceReturn,
    PurchaseOrder,
    PurchaseReceipt,
    QcAssignment,
    QcInspection,
    QcReceipt,
    QcRepairCase,
    QcReworkEvent,
    WarehouseAllocation,
    WarehouseLot,
    WarehousePick,
)

OPERATION_MODELS = {'cleanup_receipt': WarehouseLot, 'qc_receipt': QcReceipt, 'qc_assignment': QcAssignment, 'assignment': GrindingAssignment, 'movement': DepartmentWorkOrderMovement, 'inspection': QcInspection,
                    'rework': QcReworkEvent, 'warehouse': WarehousePick,
                    'outsource': OutsourceDispatch, 'outsource_return': OutsourceReturn,
                    'manual_stock': WarehouseLot, 'frozen_receipt': WarehouseLot, 'purchase': PurchaseOrder, 'purchase_receipt': PurchaseReceipt}
REVOCABLE_MODELS = tuple(dict.fromkeys(OPERATION_MODELS.values()))


def select_current(*entities):
    criteria = [with_loader_criteria(model, lambda entity: entity.revoked_at.is_(None), include_aliases=True)
                for model in REVOCABLE_MODELS]
    criteria.extend((
        with_loader_criteria(DepartmentHandoffTicket, lambda entity: entity.status.not_in(('cancelled', 'revoked')), include_aliases=True),
        with_loader_criteria(QcRepairCase, select(QcInspection.id).where(
            QcInspection.id == QcRepairCase.inspection_id, QcInspection.revoked_at.is_(None)).correlate_except(QcInspection).exists(), include_aliases=True),
        with_loader_criteria(WarehouseLot, ((WarehouseLot.receipt_movement_id.is_(None) & WarehouseLot.purchase_receipt_id.is_(None) & WarehouseLot.scrap_issue_id.is_(None) & WarehouseLot.frozen_issue_id.is_(None) & WarehouseLot.cleanup_handoff_id.is_(None)) | select(DepartmentWorkOrderMovement.id).where(
            DepartmentWorkOrderMovement.id == WarehouseLot.receipt_movement_id,
            DepartmentWorkOrderMovement.revoked_at.is_(None)).correlate_except(DepartmentWorkOrderMovement).exists() | select(PurchaseReceipt.id).where(
            PurchaseReceipt.id == WarehouseLot.purchase_receipt_id, PurchaseReceipt.revoked_at.is_(None)).correlate_except(PurchaseReceipt).exists() | select(DepartmentWorkOrderMovement.id).where(
            DepartmentWorkOrderMovement.id == WarehouseLot.scrap_issue_id, DepartmentWorkOrderMovement.revoked_at.is_(None)).correlate_except(DepartmentWorkOrderMovement).exists() | select(DepartmentWorkOrderMovement.id).where(
            DepartmentWorkOrderMovement.id == WarehouseLot.frozen_issue_id, DepartmentWorkOrderMovement.revoked_at.is_(None)).correlate_except(DepartmentWorkOrderMovement).exists() | select(DepartmentHandoffTicket.id).where(DepartmentHandoffTicket.id == WarehouseLot.cleanup_handoff_id, DepartmentHandoffTicket.status == 'received').correlate_except(DepartmentHandoffTicket).exists()), include_aliases=True),
        with_loader_criteria(WarehouseAllocation, (select(WarehousePick.id).where(
            WarehousePick.id == WarehouseAllocation.pick_id, WarehousePick.revoked_at.is_(None)).correlate_except(WarehousePick).exists() | select(DepartmentWorkOrderMovement.id).where(
            DepartmentWorkOrderMovement.id == WarehouseAllocation.issue_movement_id, DepartmentWorkOrderMovement.revoked_at.is_(None)).correlate_except(DepartmentWorkOrderMovement).exists()), include_aliases=True),
    ))
    return select(*entities).options(*criteria)


def require_effective(record):
    if record is not None and record.revoked_at is not None:
        raise DomainError('operation_revoked', '原操作已撤回，请刷新后重新登记，不能复用原提交标识', status_code=409)
