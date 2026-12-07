from typing import Literal

from pydantic import BaseModel, ConfigDict


class DepartmentResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str
    name: str
    can_receive: bool
    requires_inspection: bool
    is_warehouse: bool
    operation_codes: list[str]


class OperationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str
    name: str
    department_code: str


class WorkshopLocation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str
    name: str
    department_code: str
    group_code: str | None
    kind: Literal['workshop', 'area', 'inspection']


class WorkshopLocations(BaseModel):
    data: list[WorkshopLocation]
