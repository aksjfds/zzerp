from datetime import date
from typing import Annotated, Literal

from pydantic import Field, model_validator

from schemas.planning import PlanningModel
from schemas.table_filters import TableFilters


class DepartmentReportFilters(PlanningModel):
    table_filters: TableFilters | None = None
    report_type: Literal['issues', 'grinding_workers', 'qc_workers', 'outsource']
    date_from: date | None = None
    date_to: date | None = None
    plan_nos: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(default_factory=list, max_length=200)
    product: str = Field(default='', max_length=100)
    worker: str = Field(default='', max_length=100)
    process: str = Field(default='', max_length=100)
    vendor: str = Field(default='', max_length=100)

    @model_validator(mode='after')
    def date_range(self):
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError('开始日期不能晚于结束日期')
        return self


class DepartmentReportQuery(DepartmentReportFilters):
    page: int = Field(default=1, gt=0)
    page_size: int = Field(default=50, gt=0, le=100)
    include_total: bool = True


class DepartmentReportColumn(PlanningModel):
    key: str
    label: str
    numeric: bool


class DepartmentReportPage(PlanningModel):
    title: str
    department: str
    date_label: str
    note: str
    columns: list[DepartmentReportColumn]
    data: list[dict[str, str | None]]
    total: int | None
    has_more: bool
