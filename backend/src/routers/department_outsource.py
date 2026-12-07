from typing import Annotated

from authorization import CsrfUser, CurrentUser, production_scope
from domain import permissions as p
from fastapi import APIRouter, Depends, Query
from modules.department_outsource.api import (
    dispatch_outsource,
    dispatch_rework_outsource,
    list_orders,
    outsource_receipts,
    return_outsource,
    rework_outsource_info,
)
from schemas.outsourcing import (
    OutsourceCommandEnvelope,
    OutsourceDispatchCreate,
    OutsourceReceiptEnvelope,
    OutsourceReturnCreate,
    OutsourceReworkDispatchCreate,
    OutsourceReworkInfo,
)
from schemas.table_filters import TableFilters

from routers.department_workspace import work_order_router

router = work_order_router('outsource', list_orders)


operations = APIRouter(prefix='/production-plans', tags=['outsource'])


@operations.get('/outsourcing/rework/{ticket_id}', response_model=OutsourceReworkInfo)
def outsourcing_rework(ticket_id: int, *, user: CurrentUser):
    p.require_grant(user['permissions'], p.OUTSOURCE_VIEW)
    return rework_outsource_info(ticket_id, department_scope=production_scope(user))


@operations.post('/outsourcing/rework/{ticket_id}/dispatches', response_model=OutsourceCommandEnvelope)
def outsourcing_rework_dispatch(ticket_id: int, payload: OutsourceReworkDispatchCreate, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.OUTSOURCE_REPAIR_SEND)
    return dispatch_rework_outsource(ticket_id, payload, department_scope=production_scope(user), actor_user_id=user['id'])


@operations.get('/outsourcing/receipts', response_model=OutsourceReceiptEnvelope)
def outsourcing_receipts(page: int = Query(default=1, gt=0), page_size: int = Query(default=50, gt=0, le=100), receipt_id: int | None = Query(default=None, gt=0), *, table_filters: Annotated[TableFilters, Depends()], user: CurrentUser):
    p.require_grant(user['permissions'], p.OUTSOURCE_VIEW)
    data, total = outsource_receipts(page, page_size, department_scope=production_scope(user), receipt_id=receipt_id, table_filters=table_filters)
    return {'data': data, 'total': total}


@operations.post('/outsourcing/dispatches', response_model=OutsourceCommandEnvelope)
def outsourcing_dispatch(payload: OutsourceDispatchCreate, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.OUTSOURCE_PROCESS_PERMISSIONS[payload.process])
    return dispatch_outsource(payload, department_scope=production_scope(user), actor_user_id=user['id'])


@operations.post('/outsourcing/dispatches/{dispatch_id}/returns', response_model=OutsourceCommandEnvelope)
def outsourcing_return(dispatch_id: int, payload: OutsourceReturnCreate, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.OUTSOURCE_RETURN, p.OUTSOURCE_REPAIR_RECEIVE)
    return return_outsource(dispatch_id, payload, department_scope=production_scope(user), actor_user_id=user['id'], permissions=user['permissions'])
