from pydantic import BaseModel, ConfigDict, Field


class CatalogModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class GrindingRecordInput(CatalogModel):
    name: str = Field(min_length=1, max_length=100)
    enabled: bool = True


class GrindingRecord(GrindingRecordInput):
    id: int


class GrindingRecords(CatalogModel):
    data: list[GrindingRecord]
    total: int
