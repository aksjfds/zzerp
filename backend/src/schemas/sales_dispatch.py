from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from schemas.planning import PlanningModel


class SalesDispatchLine(PlanningModel):
    product_id: int = Field(gt=0)
    quantity: int = Field(strict=True, gt=0, le=2147483647)


class SalesDispatchCreate(PlanningModel):
    request_id: UUID
    note: str = Field(default='', max_length=1000)
    lines: list[SalesDispatchLine] = Field(min_length=1, max_length=200)

    @model_validator(mode='after')
    def unique_products(self):
        if len({line.product_id for line in self.lines}) != len(self.lines):
            raise ValueError('同一成品只能填写一次出库数')
        return self


class SalesStockChoice(PlanningModel):
    product_id: int
    stock_location: Literal['finished']
    factory_code: str
    product_name: str
    version_value: str
    available_quantity: str


class SalesStockChoicesEnvelope(PlanningModel):
    data: list[SalesStockChoice]
    remaining: dict[int, int]


class SalesDispatchEnvelope(PlanningModel):
    id: int
