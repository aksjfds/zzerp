from pydantic import BaseModel, ConfigDict, Field


class CatalogModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class WorkshopRecordInput(CatalogModel):
    workshop_code: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=100)
    enabled: bool = True


class WorkshopRecord(WorkshopRecordInput):
    id: int
    workshop_name: str


class WorkshopRecords(CatalogModel):
    data: list[WorkshopRecord]
    total: int
