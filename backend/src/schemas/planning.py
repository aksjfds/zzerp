from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from schemas.engineering import ProcessFlowPayload


class PlanningModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class PlanStockSelection(PlanningModel):
    lot_id: int = Field(strict=True, gt=0, le=9007199254740991)
    quantity: int = Field(strict=True, gt=0, le=9007199254740991)


class ProductionPlanItemCreate(PlanningModel):
    stock_lots: list[PlanStockSelection] = Field(default_factory=list, max_length=100)
    finished_stock_quantity: int = Field(default=0, strict=True, ge=0, le=2147483647)
    source_version: int | None = Field(default=None, gt=0)
    order_quantity: int = Field(strict=True, gt=0, le=2147483647)
    product_id: int = Field(gt=0)
    production_quantity: int = Field(strict=True, ge=0, le=2147483647)


    @model_validator(mode='after')
    def stock_and_production(self):
        if self.finished_stock_quantity > self.order_quantity:
            raise ValueError('库存抵扣数量不能超过订单数量')
        if self.production_quantity == 0 and self.finished_stock_quantity != self.order_quantity:
            raise ValueError('仅成品库存足额抵扣订单时，生产数量可以为零')
        return self


class ProductionPlanCreate(PlanningModel):
    customer_id: int = Field(gt=0)
    order_no: str = Field(min_length=1, max_length=200)
    order_date: date
    delivery_date: date
    items: list[ProductionPlanItemCreate] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_products(self):
        if self.delivery_date < self.order_date:
            raise ValueError("交货日期不能早于下单日期")
        if len({item.product_id for item in self.items}) != len(self.items):
            raise ValueError("同一计划不能重复选择产品")
        return self


class ProductionPlanUpdate(ProductionPlanCreate):
    expected_revision: int = Field(gt=0)


class ProductionPlanItemResponse(ProductionPlanItemCreate):
    freeze_note: str | None
    completed_quantity: str
    source_version: int
    source_version_value: str
    customer_code: str
    product_name: str
    factory_code: str


class ProductionPlanResponse(ProductionPlanCreate):
    items: list[ProductionPlanItemResponse]
    id: int
    customer_name: str
    status: Literal["draft", "confirmed", "cancelled", "completed"]
    revision: int
    confirmed_at: str | None
    confirmed_by: str | None
    completed_at: str | None
    completed_by: str | None
    created_at: str
    updated_at: str


class ProductionPlanEnvelope(PlanningModel):
    data: ProductionPlanResponse


class ProductFreezeUpdate(PlanningModel):
    expected_revision: int = Field(gt=0)
    freeze_note: str | None = Field(min_length=1, max_length=1000)


class ProductionPlanListEnvelope(PlanningModel):
    data: list[ProductionPlanResponse]
    total: int


class WorkOrderComponent(PlanningModel):
    upstream_departments: list[str]
    material_node_id: str
    part_no: str
    part_name: str
    required_quantity: str
    received_quantity: str


class WorkOrderScheduleUpdate(PlanningModel):
    expected_revisions: dict[int, int] = Field(default_factory=dict)
    scheduled_date: date | None
    expected_revision: int = Field(gt=0)


class WorkOrderScheduleResponse(PlanningModel):
    id: int
    scheduled_date: date | None
    schedule_revision: int


class WorkOrderScheduleEnvelope(PlanningModel):
    data: list[WorkOrderScheduleResponse]


class GrindingAssignmentCreate(PlanningModel):
    worker_id: int = Field(gt=0)
    process_id: int = Field(gt=0)
    quantity: int = Field(strict=True, gt=0, le=9007199254740991)
    request_id: UUID
    note: str = Field(default='', max_length=1000)


class GrindingAssignmentResponse(PlanningModel):
    id: int
    worker_id: int
    process_id: int
    worker_name: str
    process_name: str
    quantity: str
    issued_quantity: str
    remaining_quantity: str
    created_at: str
    note: str


class GrindingAssignmentEnvelope(PlanningModel):
    data: GrindingAssignmentResponse


class DepartmentWorkOrderResponse(PlanningModel):
    downstream_work_order_ids: list[int] = Field(default_factory=list)
    lost_quantity: str
    assignments: list[GrindingAssignmentResponse]
    department_occurrence: int
    upstream_departments: list[str]
    downstream_departments: list[str]
    can_issue: bool
    requires_inspection: bool
    good_quantity: str
    scrap_quantity: str
    rework_quantity: str
    scheduled_date: date | None
    schedule_revision: int
    id: int
    production_plan_id: int
    material_node_id: str
    department_node_id: str
    order_no: str
    order_quantity: int
    customer_name: str
    product_id: int
    factory_code: str
    product_name: str
    part_no: str
    part_name: str
    department_code: str
    department_name: str
    can_receive: bool
    task_quantity: int
    received_quantity: str
    issued_quantity: str
    plan_status: Literal["draft", "confirmed", "cancelled", "completed"]
    components: list[WorkOrderComponent]


class DepartmentWorkOrderListEnvelope(PlanningModel):
    data: list[DepartmentWorkOrderResponse]
    total: int


class ProgressMaterial(PlanningModel):
    order_quantity: int
    task_quantity: int
    material_node_id: str
    part_no: str
    part_name: str
    work_orders: list[DepartmentWorkOrderResponse]


class ProgressProduct(PlanningModel):
    completed_quantity: str
    order_quantity: int
    task_quantity: int
    product_id: int
    factory_code: str
    product_name: str
    materials: list[ProgressMaterial]


class ProgressPlan(PlanningModel):
    production_plan_id: int
    order_no: str
    customer_name: str
    products: list[ProgressProduct]


class ProductionProgressEnvelope(PlanningModel):
    data: list[ProgressPlan]
    total: int


class DepartmentMovementCreate(PlanningModel):
    freeze_to_warehouse: bool = False
    processing_status: str | None = Field(default=None, min_length=1, max_length=100)
    source_department_code: str | None = Field(default=None, min_length=1, max_length=50)
    assignment_id: int | None = Field(default=None, gt=0)
    quality_status: Literal['good', 'scrap'] = 'good'
    worker_id: int | None = Field(default=None, gt=0)
    process_id: int | None = Field(default=None, gt=0)
    document_type: Literal['normal', 'piecework'] = 'normal'
    direction: Literal["receipt", "issue"]
    quantity: int = Field(strict=True, gt=0, le=9007199254740991)
    note: str = Field(default="", max_length=1000)
    request_id: UUID
    receipt_source: Literal["ticket", "warehouse"] | None = None
    ticket_id: int | None = Field(default=None, gt=0)
    warehouse_pick_id: int | None = Field(default=None, gt=0)
    input_material_node_id: str | None = Field(default=None, min_length=1, max_length=100)
    target_work_order_id: int | None = Field(default=None, gt=0)


class DepartmentMovementResponse(DepartmentMovementCreate):
    assignment_worker_name: str
    assignment_process_name: str
    is_finished: bool
    display_quantity: int
    worker_name: str
    piecework_process: str
    receipt_source: Literal["external", "ticket", "warehouse"] | None
    source_department: str | None
    target_department: str | None
    receipt_movement_ids: list[int]
    id: int
    actor_username: str
    created_at: str
    ticket_no: str | None
    material_no: str
    material_name: str


class HandoffChoice(PlanningModel):
    is_warehouse: bool
    requires_processing_status: bool
    is_finished: bool
    source_units_per_item: int
    can_piecework: bool
    id: int
    label: str
    department_name: str


class WarehouseQualitySource(PlanningModel):
    code: str
    name: str
    available_quantity: str


class HandoffOptionsResponse(PlanningModel):
    freeze_to_warehouse: bool
    warehouse_quality_sources: list[WarehouseQualitySource]
    available_scrap_quantity: str | None
    available_issue_quantity: str | None
    can_receive: bool
    targets: list[HandoffChoice]


class HandoffTicketResponse(PlanningModel):
    source_record_id: int | None
    revision: int
    status: Literal['pending', 'confirmed', 'received', 'cancelled', 'revoked']
    department_code: str
    is_finished: bool
    piecework_process: str
    outsource_available_quantity: str | None
    outsource_pending_return: bool
    document_type: Literal['normal', 'piecework']
    worker_name: str
    kind: Literal["normal", "rework", "return", "warehouse", "frozen", "scrap", "terminal"]
    action: Literal["none", "receive", "inspect", "rework_receive", "rework_return", "outsource", "confirm", "frozen_receive", "qc_receive"]
    receipt_id: int | None
    can_receive: bool
    id: int
    ticket_no: str
    order_no: str
    factory_code: str
    product_name: str
    material_no: str
    material_name: str
    source_department: str
    target_department: str
    quantity: int
    received_quantity: str
    created_at: str
    note: str
    target_work_order_id: int | None
    plan_status: Literal["draft", "confirmed", "cancelled", "completed"]


class HandoffTicketListEnvelope(PlanningModel):
    data: list[HandoffTicketResponse]
    total: int


class DepartmentMovementEnvelope(PlanningModel):
    data: DepartmentMovementResponse


class DepartmentMovementListEnvelope(PlanningModel):
    data: list[DepartmentMovementResponse]
    total: int


class DepartmentLedgerMovement(DepartmentMovementResponse):
    kind: Literal['movement'] = 'movement'
    order_no: str
    factory_code: str
    product_name: str
    department_name: str


class SnapshotBomItemResponse(PlanningModel):
    id: int
    part_name: str
    part_no: str
    pcs: int
    remark: str
    sort_order: int


class PlanProductSnapshotResponse(PlanningModel):
    product_id: int
    source_version: int
    source_version_value: str
    product_name: str
    factory_code: str
    customer_code: str
    bom_items: list[SnapshotBomItemResponse]
    process_flow: ProcessFlowPayload
    department_sequences: dict[str, int]


class PlanProductSnapshotEnvelope(PlanningModel):
    data: PlanProductSnapshotResponse


class ReportOrderChoice(PlanningModel):
    value: str


class ReportOrderChoicesEnvelope(PlanningModel):
    data: list[ReportOrderChoice]
