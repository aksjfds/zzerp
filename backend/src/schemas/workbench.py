from typing import Literal
from uuid import UUID

from pydantic import Field

from schemas.planning import PlanningModel


class MaterialRequestCreate(PlanningModel):
    work_order_id: int = Field(strict=True, gt=0)
    warehouse_order_id: int = Field(strict=True, gt=0)
    group_key: str = Field(pattern=r'^[0-9a-f]{64}$')
    quantity: int = Field(strict=True, gt=0, le=9007199254740991)
    note: str = Field(default='', max_length=1000)
    request_id: UUID


class MaterialRequestAction(PlanningModel):
    action: Literal['ticket', 'reject', 'cancel']
    expected_revision: int = Field(strict=True, gt=0)
    note: str = Field(default='', max_length=1000)
