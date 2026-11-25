from schemas.planning import PlanningModel


class FinishedDeductionLot(PlanningModel):
    lot_id: int
    arrival_date: str
    reserved_quantity: int
    shipped_quantity: int
    locked_quantity: int
    released_quantity: int


class FinishedDeduction(PlanningModel):
    product_id: int
    product: str
    version: str
    requested_quantity: int
    lots: list[FinishedDeductionLot]


class MaterialStockUse(PlanningModel):
    allocation_id: int
    lot_id: int
    product: str
    material: str
    target_department: str | None
    quantity: str


class MaterialDeductionLot(PlanningModel):
    assignment_id: int
    lot_id: int
    product: str
    material: str
    reserved_quantity: str
    used_quantity: str
    locked_quantity: str
    released_quantity: str


class PlanStockDetails(PlanningModel):
    material_locks: list[MaterialDeductionLot]
    finished: list[FinishedDeduction]
    material_uses: list[MaterialStockUse]
    material_total: int
