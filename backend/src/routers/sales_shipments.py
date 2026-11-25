from typing import Annotated, Literal

from authorization import require_any_permission
from domain.permissions import (
    DEPARTMENT_WORK_ORDER_OPERATE,
    DEPARTMENT_WORK_ORDER_VIEW,
    PLAN_EDIT,
    PLAN_VIEW,
)
from fastapi import APIRouter, Depends, Query
from modules.planning.api import (
    change_shipment,
    create_shipment,
    list_shipments,
    shipment_order_items,
    shipment_orders,
)
from schemas.shipments import (
    ShipmentCommand,
    ShipmentCreate,
    ShipmentOrderEnvelope,
    ShipmentOrderItemsEnvelope,
    ShipmentsEnvelope,
)

router = APIRouter(prefix='/sales-shipments', tags=['sales-shipments'])
BusinessReader = Annotated[dict, Depends(require_any_permission(PLAN_VIEW))]
BusinessOperator = Annotated[dict, Depends(require_any_permission(PLAN_EDIT, csrf=True))]
WarehouseOperator = Annotated[dict, Depends(require_any_permission(DEPARTMENT_WORK_ORDER_OPERATE, csrf=True))]
ShipmentReader = Annotated[dict, Depends(require_any_permission(PLAN_VIEW, DEPARTMENT_WORK_ORDER_VIEW))]


@router.get('/orders', response_model=ShipmentOrderEnvelope)
def order_choices(keyword: str = Query(default='', max_length=200), *, user: BusinessReader):
    return {'data': shipment_orders(keyword.strip(), department_scope=user['department_code'])}


@router.get('/orders/{plan_id}/items', response_model=ShipmentOrderItemsEnvelope)
def order_items(plan_id: int, *, user: BusinessReader):
    return {'data': shipment_order_items(plan_id, department_scope=user['department_code'])}


@router.get('', response_model=ShipmentsEnvelope)
def shipment_list(page: int = Query(default=1, gt=0), page_size: int = Query(default=30, gt=0, le=100),
                  status: Literal['pending', 'shipped', 'cancelled'] | None = None, *, user: ShipmentReader):
    data, total = list_shipments(page, page_size, status, department_scope=user['department_code'])
    return {'data': data, 'total': total}


@router.post('', response_model=ShipmentCommand)
def shipment_create(payload: ShipmentCreate, *, user: BusinessOperator):
    return create_shipment(payload, department_scope=user['department_code'], actor_user_id=user['id'])


@router.post('/{shipment_id}/confirm', response_model=ShipmentCommand)
def shipment_confirm(shipment_id: int, *, user: WarehouseOperator):
    return change_shipment(shipment_id, 'shipped', department_scope=user['department_code'], actor_user_id=user['id'])


@router.post('/{shipment_id}/cancel', response_model=ShipmentCommand)
def shipment_cancel(shipment_id: int, *, user: BusinessOperator):
    return change_shipment(shipment_id, 'cancelled', department_scope=user['department_code'], actor_user_id=user['id'])
