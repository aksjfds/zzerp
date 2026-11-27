from typing import Literal

from pydantic import Field

from schemas.planning import DepartmentLedgerMovement, PlanningModel

OperationKind = Literal['cleanup_receipt', 'qc_receipt', 'qc_assignment', 'assignment', 'manual_stock', 'frozen_receipt', 'movement', 'inspection', 'rework', 'warehouse', 'outsource', 'outsource_return', 'purchase', 'purchase_receipt']


class RevokeOperation(PlanningModel):
    reason: str = Field(min_length=1, max_length=1000)


class OperationRow(PlanningModel):
    kind: OperationKind | Literal['sales']
    id: int
    label: str
    plan_no: str
    order_no: str | None = None
    product: str
    material: str
    quantity: str
    actor_username: str
    created_at: str
    note: str
    revoked_at: str | None
    revoked_by: str | None
    revoke_reason: str | None


class DepartmentLedgerRecord(OperationRow):
    version_value: str = ""
    ticket_nos: list[str] = Field(default_factory=list)
    counterpart: str
    can_revoke: bool
    revoke_blocker: str | None
    movement: DepartmentLedgerMovement | None


class DepartmentLedgerEnvelope(PlanningModel):
    data: list[DepartmentLedgerRecord]
    total: int
