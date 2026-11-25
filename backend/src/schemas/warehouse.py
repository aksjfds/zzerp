from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from schemas.planning import PlanningModel


class WarehouseDispatchCreate(PlanningModel):
    material_assignment_id: int = Field(gt=0)
    frozen_lot_id: int | None = Field(default=None, gt=0)
    product_id: int = Field(gt=0)
    material_key: str = Field(pattern=r'^[0-9a-f]{64}$')
    warehouse_order_id: int = Field(gt=0)
    quantity: int = Field(strict=True, gt=0, le=9007199254740991)
    request_id: UUID
    note: str = Field(default='', max_length=1000)


class WarehouseDispatchEnvelope(PlanningModel):
    id: int


class CompletedStockStep(PlanningModel):
    sequence: int
    department: str


class WarehouseStock(PlanningModel):
    source_version_value: str
    frozen_transfer: bool
    source_department: str | None
    processing_status: str | None
    completed_step: CompletedStockStep | None
    finished_version_value: str
    reserved_quantity: str
    stock_location: Literal['transit', 'finished', 'scrap']
    id: int
    arrival_date: str
    product_id: int
    material_key: str
    product: str
    material: str
    available_quantity: str


class WarehouseStocksEnvelope(PlanningModel):
    data: list[WarehouseStock]
    total: int


class WarehousePickRow(PlanningModel):
    ticket_no: str
    id: int
    order_no: str
    product: str
    material: str
    quantity: str
    department: str
    actor_username: str
    created_at: str
    sources: str
    note: str


class WarehousePicksEnvelope(PlanningModel):
    data: list[WarehousePickRow]
    total: int


class WarehouseDispatchPlan(PlanningModel):
    id: int
    order_no: str


class WarehouseDispatchPlansEnvelope(PlanningModel):
    data: list[WarehouseDispatchPlan]


class WarehouseDispatchTarget(PlanningModel):
    material_assignment_id: int
    department_sequence: int
    is_finished: bool
    source_units_per_item: int
    source_department: str
    target_order_id: int
    warehouse_order_id: int
    department: str
    material: str
    available_quantity: str


class WarehouseDispatchTargetsEnvelope(PlanningModel):
    data: list[WarehouseDispatchTarget]


class WarehouseManualCreate(PlanningModel):
    source_version: int = Field(gt=0)
    completed_material_node_id: str | None = Field(default=None, min_length=1)
    completed_department_node_id: str | None = Field(default=None, min_length=1)
    source_department_code: str = Field(min_length=1, max_length=50)
    processing_status: str = Field(min_length=1, max_length=100)
    finished_version: int | None = Field(default=None, gt=0)
    stock_location: Literal['transit', 'finished', 'scrap'] = 'transit'
    product_id: int = Field(gt=0)
    material_key: str = Field(pattern=r'^[0-9a-f]{64}$')
    quantity: int = Field(strict=True, gt=0, le=9007199254740991)
    note: str = Field(min_length=1, max_length=1000)
    request_id: UUID


    @model_validator(mode='after')
    def finished_version_required(self):
        if (self.stock_location == 'finished') != (self.finished_version is not None):
            raise ValueError('成品入库须指定当前外观版本，其他仓位不填写成品版本')
        return self


class WarehouseDepartmentChoice(PlanningModel):
    code: str
    name: str


class WarehouseCatalogEnvelope(PlanningModel):
    checkpoints: list[dict] = Field(default_factory=list)
    departments: list[WarehouseDepartmentChoice] = Field(default_factory=list)
    finished_material_key: str = ''
    source_version: int | None = None
    source_version_value: str = ''
    data: list[dict]
class FrozenTransferReceipt(PlanningModel):
    quantity: int = Field(strict=True, gt=0, le=9007199254740991)
    request_id: UUID
    note: str = Field(default='', max_length=1000)


class FrozenTransferRow(PlanningModel):
    id: int
    ticket_no: str
    order_no: str
    product: str
    material: str
    source_department: str
    completed_step: int
    processing_status: str
    quantity: int
    created_at: str
    note: str


class FrozenTransfersEnvelope(PlanningModel):
    data: list[FrozenTransferRow]
    total: int
