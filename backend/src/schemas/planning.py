from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from schemas.engineering import ProcessFlowPayload
from schemas.organization import WorkshopLocation


class PlanningModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)




class PreparationPartCreate(PlanningModel):
    part_node_id: str = Field(min_length=1, max_length=100)
    first_department_node_id: str = Field(min_length=1, max_length=100)
    plan_quantity: int = Field(strict=True, gt=0, le=2147483647)


class PreparationPartResponse(PreparationPartCreate):
    completed_quantity: int = 0
    part_no: str
    part_name: str
    first_department_name: str
    first_department_code: str


class PreparationFirstDepartment(PlanningModel):
    id: str
    name: str
    code: str


class PreparationPartChoice(PlanningModel):
    part_node_id: str
    part_no: str
    part_name: str
    first_departments: list[PreparationFirstDepartment]


class PreparationPartsEnvelope(PlanningModel):
    data: list[PreparationPartChoice]


class ProductionPlanItemCreate(PlanningModel):
    preparation_parts: list[PreparationPartCreate] = Field(default_factory=list)
    version: int = Field(strict=True, gt=0)
    customer_order_item_id: int | None = Field(default=None, strict=True, gt=0)
    product_id: int = Field(gt=0)
    plan_quantity: int = Field(strict=True, gt=0, le=2147483647)




class ProductionPlanCreate(PlanningModel):
    kind: Literal['order', 'stock']
    customer_order_id: int | None = Field(default=None, gt=0)
    plan_no: str = Field(default='', max_length=200)
    items: list[ProductionPlanItemCreate] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_products(self):
        for item in self.items:
            if not item.preparation_parts:
                continue
            if self.kind != 'stock':
                raise ValueError('仅备料计划可以选择配件及首步')
            if len({part.part_node_id for part in item.preparation_parts}) != len(item.preparation_parts):
                raise ValueError('请选择不重复的备料配件')
            if sum(part.plan_quantity for part in item.preparation_parts) != item.plan_quantity:
                raise ValueError('配件备料的计划数应等于所选配件件数合计')
        if (self.kind == 'order') != (self.customer_order_id is not None):
            raise ValueError('生产计划必须选择客户订单，备料计划不关联客户订单')
        if any((item.customer_order_item_id is not None) != (self.kind == 'order') for item in self.items):
            raise ValueError('生产计划逐行关联订单明细，备料计划不关联订单明细')
        if len({(item.product_id, item.version) for item in self.items}) != len(self.items):
            raise ValueError('同一计划不能重复选择同产品同版本')
        return self


class ProductionPlanUpdate(ProductionPlanCreate):
    plan_no: str = Field(min_length=1, max_length=200)
    expected_revision: int = Field(gt=0)


class ProductionPlanItemResponse(PlanningModel):
    plan_item_id: int
    customer_order_item_id: int | None
    order_appearance: str | None
    order_product_name: str | None
    product_id: int
    plan_quantity: int
    order_quantity: int | None = Field(description="关联客户订单明细的订单数，只读")
    preparation_parts: list[PreparationPartResponse]
    freeze_note: str | None
    completed_quantity: str
    version: int
    version_value: str
    customer_code: str
    product_name: str
    factory_code: str


class ProductionPlanResponse(PlanningModel):
    kind: Literal['order', 'stock']
    customer_order_id: int | None
    customer_id: int | None
    order_date: date | None = Field(description="关联客户订单的下单日期，只读")
    delivery_date: date | None = Field(description="关联客户订单的交货日期，只读")
    can_edit: bool
    can_delete: bool
    plan_no: str = Field(min_length=1, max_length=200)
    order_no: str | None
    can_unconfirm: bool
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


class OrderPlanLink(PlanningModel):
    customer_order_id: int
    customer_order_item_id: int
    plan_item_id: int
    plan_id: int
    plan_no: str
    version_value: str


class OrderPlanLinksEnvelope(PlanningModel):
    data: list[OrderPlanLink]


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


class ProductScheduleItem(PlanningModel):
    id: int = Field(strict=True, gt=0)
    scheduled_date: date | None
    expected_revision: int = Field(strict=True, gt=0)


class ProductScheduleUpdate(PlanningModel):
    items: list[ProductScheduleItem] = Field(min_length=1)


class WorkOrderScheduleEnvelope(PlanningModel):
    data: list[WorkOrderScheduleResponse]


class WorkshopAssignmentOptions(PlanningModel):
    workshops: list[WorkshopLocation]
    available_quantity: str


class WorkshopAssignmentOptionsEnvelope(PlanningModel):
    data: WorkshopAssignmentOptions


class WorkshopAssignmentCreate(PlanningModel):
    workshop_code: str = Field(min_length=1, max_length=50)
    worker_id: int = Field(gt=0)
    process_id: int = Field(gt=0)
    quantity: int = Field(strict=True, gt=0, le=9007199254740991)
    request_id: UUID
    note: str = Field(default='', max_length=1000)


class WorkshopAssignmentResponse(PlanningModel):
    workshop_code: str
    workshop_name: str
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


class WorkshopAssignmentEnvelope(PlanningModel):
    data: WorkshopAssignmentResponse


class DepartmentWorkOrderResponse(PlanningModel):
    execution_target_code: str
    is_frozen: bool
    version_value: str
    preparation_type: Literal['finished', 'parts'] | None = None
    downstream_work_order_ids: list[int] = Field(default_factory=list)
    lost_quantity: str
    assignments: list[WorkshopAssignmentResponse]
    department_occurrence: int
    upstream_departments: list[str]
    downstream_departments: list[str]
    can_issue: bool
    supports_workshop_assignment: bool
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
    plan_no: str
    order_quantity: int | None
    customer_name: str
    plan_item_id: int
    product_id: int
    factory_code: str
    product_name: str
    part_no: str
    part_name: str
    department_code: str
    department_name: str
    can_receive: bool
    plan_quantity: int
    received_quantity: str
    issued_quantity: str
    plan_status: Literal["draft", "confirmed", "cancelled", "completed"]
    components: list[WorkOrderComponent]


class DepartmentWorkOrderListEnvelope(PlanningModel):
    data: list[DepartmentWorkOrderResponse]
    total: int


class ProgressWorkOrder(DepartmentWorkOrderResponse):
    schedule_rank: int


class ProgressMaterialLabel(PlanningModel):
    part_no: str
    part_name: str


class ProgressMaterial(ProgressMaterialLabel):
    order_quantity: int | None
    plan_quantity: int
    material_node_id: str
    work_orders: list[ProgressWorkOrder]


class ProgressProduct(PlanningModel):
    plan_item_id: int
    version_value: str
    preparation_type: Literal['finished', 'parts'] | None = None
    completed_quantity: str
    order_quantity: int | None
    plan_quantity: int
    product_id: int
    factory_code: str
    product_name: str
    materials: list[ProgressMaterial]
    search_materials: list[ProgressMaterialLabel] = Field(default_factory=list)
    plan_status: Literal["draft", "confirmed", "cancelled", "completed"] | None = None
    can_schedule: bool = False


class ProgressPlan(PlanningModel):
    production_plan_id: int
    plan_no: str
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
    direction: Literal["receipt", "issue"]
    quantity: int = Field(strict=True, gt=0, le=9007199254740991)
    note: str = Field(default="", max_length=1000)
    request_id: UUID
    receipt_source: Literal["ticket", "warehouse"] | None = None
    ticket_id: int | None = Field(default=None, gt=0)
    warehouse_pick_id: int | None = Field(default=None, gt=0)
    output_material_node_id: str | None = Field(default=None, min_length=1, max_length=100)
    input_material_node_id: str | None = Field(default=None, min_length=1, max_length=100)
    target_work_order_id: int | None = Field(default=None, gt=0)


class DepartmentMovementResponse(DepartmentMovementCreate):
    worker_id: int | None
    process_id: int | None
    document_type: Literal['normal', 'piecework']
    version_value: str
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
    original_worker_id: int | None = None
    frozen_product: bool = False
    version_value: str = ""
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
    kind: Literal["normal", "rework", "return", "warehouse", "frozen", "component", "scrap", "terminal", "sales"]
    action: Literal["none", "receive", "inspect", "rework_receive", "rework_return", "outsource", "confirm", "frozen_receive", "qc_receive", "cleanup_receive"]
    receipt_id: int | None
    can_receive: bool
    id: int
    ticket_no: str
    order_no: str | None = None
    plan_no: str
    factory_code: str
    product_name: str
    material_no: str
    material_name: str
    source_department: str
    target_department: str
    target_operation_code: str | None = None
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
    plan_no: str
    factory_code: str
    product_name: str
    department_name: str


class PlanBomItemResponse(PlanningModel):
    id: int
    part_name: str
    part_no: str
    pcs: int
    remark: str
    sort_order: int


class PlanProductDesignResponse(PlanningModel):
    product_id: int
    version: int
    version_value: str
    product_name: str
    factory_code: str
    customer_code: str
    bom_items: list[PlanBomItemResponse]
    process_flow: ProcessFlowPayload


class PlanProductDesignEnvelope(PlanningModel):
    data: PlanProductDesignResponse


class ReportPlanChoice(PlanningModel):
    value: str


class ReportPlanChoicesEnvelope(PlanningModel):
    data: list[ReportPlanChoice]
