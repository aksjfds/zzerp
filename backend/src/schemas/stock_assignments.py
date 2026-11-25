from pydantic import Field

from schemas.planning import PlanningModel


class StockAssignmentRow(PlanningModel):
    id: int | None = Field(default=None, gt=0)
    product_id: int = Field(gt=0)
    lot_id: int = Field(gt=0)
    quantity: int = Field(strict=True, gt=0, le=9007199254740991)
    target_work_order_id: int | None = Field(default=None, gt=0)


class StockAssignmentUpdate(PlanningModel):
    expected_revision: int = Field(gt=0)
    rows: list[StockAssignmentRow] = Field(max_length=500)
