from datetime import date
from typing import Annotated, Literal

from pydantic import Field

from schemas.planning import PlanningModel


class ProductionReportExport(PlanningModel):
    product: str = Field(default='', max_length=200)
    report_type: Literal['summary', 'department'] = 'summary'
    department_code: str | None = Field(default=None, max_length=100)
    plan_nos: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(default_factory=list)
    delivery_from: date | None = None
    delivery_to: date | None = None
