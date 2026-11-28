from typing import Literal

from pydantic import BaseModel, Field


class TableFilters(BaseModel):
    search: str = Field(default='', max_length=200)
    time_field: str | None = Field(default=None, max_length=50)
    time_order: Literal['asc', 'desc'] = 'asc'
