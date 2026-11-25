from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from schemas.planning import PlanningModel


class ShipmentLine(PlanningModel):
    product_id: int = Field(gt=0)
    quantity: int = Field(strict=True, gt=0, le=2147483647)


class ShipmentCreate(PlanningModel):
    production_plan_id: int = Field(gt=0)
    request_id: UUID
    note: str = Field(default='', max_length=1000)
    items: list[ShipmentLine] = Field(min_length=1, max_length=100)

    @model_validator(mode='after')
    def unique_products(self):
        if len({item.product_id for item in self.items}) != len(self.items):
            raise ValueError('同一产品只能选择一次')
        return self


class ShipmentOrder(PlanningModel):
    id: int
    order_no: str


class ShipmentOrderEnvelope(PlanningModel):
    data: list[ShipmentOrder]


class ShipmentProduct(PlanningModel):
    product_id: int
    product: str
    version: str


class ShipmentOrderItem(ShipmentProduct):
    order_quantity: int
    pending_quantity: int
    shipped_quantity: int


class ShipmentOrderItemsEnvelope(PlanningModel):
    data: list[ShipmentOrderItem]


class ShipmentLot(PlanningModel):
    lot_id: int
    quantity: int


class ShipmentItem(ShipmentLine, ShipmentProduct):
    lots: list[ShipmentLot]


class ShipmentRow(PlanningModel):
    id: int
    order_no: str
    status: Literal['pending', 'shipped', 'cancelled']
    note: str
    created_at: str
    handled_at: str | None
    requested_by: str
    handled_by: str | None
    items: list[ShipmentItem]


class ShipmentsEnvelope(PlanningModel):
    data: list[ShipmentRow]
    total: int


class ShipmentCommand(PlanningModel):
    id: int
