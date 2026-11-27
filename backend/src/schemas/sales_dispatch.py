from uuid import UUID

from pydantic import Field, model_validator

from schemas.planning import PlanningModel


class SalesDispatchLine(PlanningModel):
    product_id: int = Field(gt=0)
    lot_id: int = Field(gt=0)
    quantity: int = Field(strict=True, gt=0, le=2147483647)


class SalesDispatchCreate(PlanningModel):
    request_id: UUID
    note: str = Field(default='', max_length=1000)
    lines: list[SalesDispatchLine] = Field(min_length=1, max_length=200)

    @model_validator(mode='after')
    def unique_lots(self):
        if len({line.lot_id for line in self.lines}) != len(self.lines):
            raise ValueError('同一库存只能选择一次')
        return self


class SalesStockChoice(PlanningModel):
    id: int
    product_id: int
    version_value: str
    available_quantity: int
    arrival_date: str


class SalesStockChoicesEnvelope(PlanningModel):
    data: list[SalesStockChoice]
    remaining: dict[int, int]


class SalesDispatchEnvelope(PlanningModel):
    ids: list[int]
