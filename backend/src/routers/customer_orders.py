from datetime import date
from typing import Annotated

from authorization import CsrfUser, require_any_permission
from domain import permissions as p
from fastapi import APIRouter, Depends, Query
from modules.customer_orders.api import (
    close_order,
    create_order,
    get_order,
    list_orders,
)
from schemas.customer_orders import CustomerOrderClose, CustomerOrderCreate
from schemas.table_filters import TableFilters

router = APIRouter(prefix='/customer-orders', tags=['customer-orders'])
Reader = Annotated[dict, Depends(require_any_permission('order:view'))]
Writer = Annotated[dict, Depends(require_any_permission('order:add', csrf=True))]


@router.get('')
def orders(table_filters: Annotated[TableFilters, Depends()], user: Reader, page: int = Query(default=1, gt=0), page_size: int = Query(default=50, gt=0, le=200),
           keyword: str = Query(default='', max_length=200), product_keyword: str = Query(default='', max_length=200),
           order_date_from: date | None = None, order_date_to: date | None = None,
           delivery_date_from: date | None = None, delivery_date_to: date | None = None,
           order_id: int | None = Query(default=None, gt=0), is_closed: bool | None = None):
    rows, total = list_orders(page, page_size, keyword, product_keyword=product_keyword,
                              order_date_from=order_date_from, order_date_to=order_date_to,
                              delivery_date_from=delivery_date_from, delivery_date_to=delivery_date_to, order_id=order_id,
                              is_closed=is_closed, table_filters=table_filters)
    return {'data': rows, 'total': total}


@router.post('')
def create(payload: CustomerOrderCreate, user: Writer):
    return {'data': create_order(payload)}


@router.get('/{order_id}')
def detail(order_id: int, user: Reader):
    return {'data': get_order(order_id)}


@router.post('/{order_id}/close')
def close(order_id: int, payload: CustomerOrderClose, user: CsrfUser):
    p.require_grant(user['permissions'], p.ORDER_CLOSE)
    return {'data': close_order(order_id, payload, actor_user_id=user['id'])}
