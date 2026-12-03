from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from schemas.planning import PlanningModel


class WarehouseDispatchCreate(PlanningModel):
    frozen_lot_id: int | None = Field(default=None, gt=0)
    product_id: int = Field(gt=0)
    material_key: str = Field(pattern=r'^[0-9a-f]{64}$')
    warehouse_order_id: int = Field(gt=0)
    quantity: int = Field(strict=True, gt=0, le=9007199254740991)
    request_id: UUID
    note: str = Field(default='', max_length=1000)


class WarehouseDispatchEnvelope(PlanningModel):
    id: int


class WarehouseStock(PlanningModel):
    version_value: str
    frozen_transfer: bool
    source_department: str | None
    processing_status: str | None
    completed_department: str | None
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


class WarehouseStockGroup(PlanningModel):
    stock_location: Literal['transit', 'finished', 'scrap']
    factory_code: str
    name: str
    search_labels: list[tuple[str, str]]
    batch_ids: list[int]
    oldest_rank: int
    stock: WarehouseStock | None


class WarehouseStockGroupsEnvelope(PlanningModel):
    data: list[WarehouseStockGroup]
    total: int


class SalesFinishedStock(PlanningModel):
    product: str
    version_value: str
    available_quantity: str
    reserved_quantity: str


class SalesFinishedStocksEnvelope(PlanningModel):
    data: list[SalesFinishedStock]
    total: int


class WarehousePickRow(PlanningModel):
    ticket_no: str
    id: int
    plan_no: str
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
    plan_no: str


class WarehouseDispatchPlansEnvelope(PlanningModel):
    data: list[WarehouseDispatchPlan]


class WarehouseDispatchTarget(PlanningModel):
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
    version: int = Field(gt=0)
    completed_material_node_id: str | None = Field(default=None, min_length=1)
    completed_department_node_id: str | None = Field(default=None, min_length=1)
    processing_status: str | None = Field(default=None, min_length=1, max_length=100)
    stock_location: Literal['transit', 'finished', 'scrap'] = 'transit'
    product_id: int = Field(gt=0)
    material_key: str = Field(pattern=r'^[0-9a-f]{64}$')
    quantity: int = Field(strict=True, gt=0, le=9007199254740991)
    note: str = Field(min_length=1, max_length=1000)
    request_id: UUID


    @model_validator(mode='after')
    def validate_material_origin(self):
        if self.stock_location == 'finished':
            if self.completed_material_node_id is not None or self.completed_department_node_id is not None or self.processing_status is not None:
                raise ValueError('无来源成品入库不填写来源部门和加工状态')
        elif not self.completed_material_node_id or not self.completed_department_node_id or not self.processing_status:
            raise ValueError('配件须选择来源部门并填写加工状态')
        return self


class WarehouseDepartmentChoice(PlanningModel):
    code: str
    name: str


class WarehouseVersionChoice(PlanningModel):
    version: int
    value: str


class WarehouseCatalogEnvelope(PlanningModel):
    versions: list[WarehouseVersionChoice] = Field(default_factory=list)
    checkpoints: list[dict] = Field(default_factory=list)
    departments: list[WarehouseDepartmentChoice] = Field(default_factory=list)
    finished_material_key: str = ''
    version: int | None = None
    version_value: str = ''
    data: list[dict]
class FrozenTransferReceipt(PlanningModel):
    quantity: int = Field(strict=True, gt=0, le=9007199254740991)
    request_id: UUID
    note: str = Field(default='', max_length=1000)


class FrozenTransferRow(PlanningModel):
    version_value: str
    material_no: str
    id: int
    ticket_no: str
    plan_no: str
    product: str
    material: str
    source_department: str
    processing_status: str
    quantity: int
    created_at: str
    note: str


class FrozenTransfersEnvelope(PlanningModel):
    data: list[FrozenTransferRow]
    total: int
