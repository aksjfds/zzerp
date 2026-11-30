from uuid import UUID

from pydantic import Field

from schemas.planning import DepartmentWorkOrderResponse, PlanningModel


class PurchaseCommand(PlanningModel):
    quantity: int = Field(strict=True, gt=0, le=9007199254740991)
    note: str = Field(default='', max_length=1000)
    request_id: UUID


class PurchaseCreate(PurchaseCommand):
    vendor: str = Field(min_length=1, max_length=100)
    purchase_no: str = Field(min_length=1, max_length=100)


class PurchaseDispatchCreate(PurchaseCommand):
    target_work_order_id: int = Field(gt=0)
    warehouse_order_id: int = Field(gt=0)


class PurchaseDispatchEnvelope(PlanningModel):
    ticket_count: int


class PurchaseCommandEnvelope(PlanningModel):
    id: int


class PurchaseRecord(PlanningModel):
    id: int
    vendor: str
    purchase_no: str
    quantity: str
    note: str
    actor_username: str
    created_at: str
    received_quantity: str
    remaining_quantity: str


class PurchaseWorkOrder(DepartmentWorkOrderResponse):
    purchases: list[PurchaseRecord]


class PurchaseWorkOrderEnvelope(PlanningModel):
    data: list[PurchaseWorkOrder]
    total: int


class PurchaseMaterial(PlanningModel):
    order: DepartmentWorkOrderResponse
    held_quantity: str
    available_quantity: str


class PurchaseMaterialsEnvelope(PlanningModel):
    data: list[PurchaseMaterial]
    total: int
