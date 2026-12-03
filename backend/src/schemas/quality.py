from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from schemas.planning import DepartmentWorkOrderResponse, PlanningModel


class QcScrapIssue(PlanningModel):
    order_id: int = Field(gt=0)
    quantity: int = Field(strict=True, gt=0, le=9007199254740991)
    request_id: UUID


class QcScrapBatch(PlanningModel):
    items: list[QcScrapIssue] = Field(min_length=1, max_length=100)
    note: str = Field(default='', max_length=1000)

    @model_validator(mode='after')
    def unique_rows(self):
        if len({item.order_id for item in self.items}) != len(self.items):
            raise ValueError('同一工单只能选择一次')
        if len({item.request_id for item in self.items}) != len(self.items):
            raise ValueError('每条明细须有独立提交标识')
        return self


class QcScrapBatchEnvelope(PlanningModel):
    handoff_ids: list[int]


class QcInspectionCreate(PlanningModel):
    assignment_id: int = Field(gt=0)
    lost_quantity: int = Field(default=0, ge=0, le=9007199254740991, strict=True)
    good_quantity: int = Field(ge=0, le=9007199254740991, strict=True)
    scrap_quantity: int = Field(ge=0, le=9007199254740991, strict=True)
    rework_quantity: int = Field(ge=0, le=9007199254740991, strict=True)
    repair_department_code: str | None = Field(default=None, min_length=1, max_length=100)
    repair_kind: Literal['original', 'cross'] | None = None
    request_id: UUID
    note: str = Field(default='', max_length=2000)


class QcReworkAction(PlanningModel):
    worker_id: int | None = Field(default=None, gt=0)
    action: Literal['receive', 'return']
    quantity: int | None = Field(default=None, strict=True, gt=0, le=9007199254740991)
    repaired_quantity: int | None = Field(default=None, strict=True, ge=0, le=9007199254740991)
    unrepaired_quantity: int | None = Field(default=None, strict=True, ge=0, le=9007199254740991)
    request_id: UUID
    note: str = Field(default='', max_length=2000)

    @model_validator(mode='after')
    def action_quantities(self):
        if self.action == 'receive':
            if self.worker_id is not None or self.quantity is None or self.repaired_quantity is not None or self.unrepaired_quantity is not None:
                raise ValueError('接收返修只填写实际接收数量')
        elif self.quantity is not None or self.repaired_quantity is None or self.unrepaired_quantity is None:
            raise ValueError('回交QC须填写修好数及未修好数')
        return self


class QcCommandResult(PlanningModel):
    id: int


class QcWorkerSave(PlanningModel):
    name: str = Field(min_length=1, max_length=100)
    enabled: bool = True


class QcReceiptCreate(PlanningModel):
    quantity: int = Field(strict=True, gt=0, le=9007199254740991)
    note: str = Field(default='', max_length=2000)
    request_id: UUID


class QcAssignmentCreate(QcReceiptCreate):
    worker_id: int = Field(gt=0)


class QcWorkerRow(QcWorkerSave):
    id: int


class QcWorkersEnvelope(PlanningModel):
    data: list[QcWorkerRow]


class QcWorkerEnvelope(PlanningModel):
    data: QcWorkerRow


class QcAssignmentRow(PlanningModel):
    id: int
    worker_name: str
    quantity: int
    inspected: bool
    created_at: str
    note: str


class QcReceiptRow(PlanningModel):
    id: int
    work_order_id: int
    factory_code: str
    product_name: str
    version_value: str
    material_no: str
    material_name: str
    handoff_no: str
    document_type: Literal['normal', 'piecework']
    worker_name: str
    plan_no: str
    plan_status: Literal['draft', 'confirmed', 'cancelled', 'completed']
    quantity: int
    available_quantity: int
    source_kind: Literal['handoff', 'warehouse', 'return']
    source_id: int
    assignments: list[QcAssignmentRow]
    created_at: str


class QcReceiptsEnvelope(PlanningModel):
    data: list[QcReceiptRow]
    total: int


class QcMaterialRow(PlanningModel):
    receipts: list[QcReceiptRow] = Field(default_factory=list)
    order: DepartmentWorkOrderResponse
    available_good: str
    available_scrap: str


class QcMaterialsEnvelope(PlanningModel):
    data: list[QcMaterialRow]
    total: int


class QcCommandEnvelope(PlanningModel):
    data: QcCommandResult


class QcRow(PlanningModel):
    qc_worker_name: str
    version_value: str
    lost_quantity: str
    repair_kind: Literal['original', 'cross'] | None = None
    repair_worker_name: str = ''
    id: int
    work_order_id: int
    source_ref: str = ''
    plan_no: str
    product: str
    material: str
    department: str
    quantity: str
    plan_status: str
    created_at: str
    actor_username: str = ''
    note: str = ''
    good_quantity: str = ''
    scrap_quantity: str = ''
    rework_quantity: str = ''
    repair_department: str = ''



class QcTimelineEvent(PlanningModel):
    worker_id: int | None
    worker_name: str
    key: str
    kind: Literal['inspection', 'receive', 'return']
    round: int = Field(ge=0)
    created_at: str
    actor_username: str
    department: str
    quantity: str
    ticket_no: str
    note: str
    repaired_quantity: str
    unrepaired_quantity: str
    inspection: QcRow | None


class QcBatch(PlanningModel):
    version_value: str
    id: int
    source_ref: str
    plan_no: str
    product: str
    material: str
    quantity: str
    status: Literal['stocked', 'awaiting_stock', 'finished', 'awaiting_repair_receipt', 'repairing', 'awaiting_reinspection']
    events: list[QcTimelineEvent]


class QcListEnvelope(PlanningModel):
    data: list[QcBatch]
    total: int


class QcTarget(PlanningModel):
    code: str
    label: str


class QcTargetsEnvelope(PlanningModel):
    data: list[QcTarget]


class QcOrigin(PlanningModel):
    department_code: str
    worker_name: str


class QcOriginEnvelope(PlanningModel):
    data: QcOrigin


class WorkerTicket(PlanningModel):
    version_value: str
    lost_quantity: str
    defective_quantity: str
    piecework_process: str
    id: str
    ticket_no: str
    quantity: str
    good_quantity: str
    scrap_quantity: str
    unsettled_quantity: str
    first_only: bool
    created_at: str
    note: str
    plan_no: str
    product: str
    material: str
    events: list[QcTimelineEvent]


class WorkerResult(PlanningModel):
    lost_quantity: str
    defective_quantity: str
    worker_id: int
    worker_name: str
    quantity: str
    good_quantity: str
    scrap_quantity: str
    unsettled_quantity: str
    tickets: list[WorkerTicket]


class WorkerEnvelope(PlanningModel):
    data: list[WorkerResult]
    total: int


class QcWorkerWorkload(PlanningModel):
    worker_id: int
    worker_name: str
    enabled: bool
    assigned_quantity: str
    inspected_quantity: str
    pending_quantity: str
    good_quantity: str
    scrap_quantity: str
    rework_quantity: str
    lost_quantity: str


class QcWorkerWorkloadEnvelope(PlanningModel):
    data: list[QcWorkerWorkload]
    total: int


class QcWorkerAssignmentRow(PlanningModel):
    version_value: str
    id: int
    worker_name: str
    plan_no: str
    product: str
    material: str
    quantity: str
    created_at: str
    inspected_at: str | None
    good_quantity: str | None
    scrap_quantity: str | None
    rework_quantity: str | None
    lost_quantity: str | None


class QcWorkerAssignmentsEnvelope(PlanningModel):
    data: list[QcWorkerAssignmentRow]
    total: int
