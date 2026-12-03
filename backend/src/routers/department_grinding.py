from typing import Annotated

from authorization import CsrfUser, CurrentUser
from domain import permissions as p
from fastapi import APIRouter, Depends, Query
from modules.department_grinding.api import (
    create_assignment,
    list_orders,
    worker_piecework,
)
from schemas.planning import GrindingAssignmentCreate, GrindingAssignmentEnvelope
from schemas.quality import WorkerEnvelope
from schemas.table_filters import TableFilters

from routers.department_workspace import work_order_router

router = work_order_router('grinding', list_orders)


operations = APIRouter(prefix='/production-plans', tags=['grinding'])


@operations.post('/department-work-orders/{order_id}/assignments', response_model=GrindingAssignmentEnvelope)
def grinding_assignment_create(order_id: int, payload: GrindingAssignmentCreate, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.GRIND_ASSIGN)
    return {'data': create_assignment(order_id, payload, department_scope=user['department_code'], actor_user_id=user['id'])}


@operations.get('/piecework/workers', response_model=WorkerEnvelope)
def piecework_workers(page: int = Query(default=1, gt=0), page_size: int = Query(default=20, gt=0, le=50), worker_name: str | None = Query(default=None, max_length=100), plan_no: str = Query(default='', max_length=200), product: str = Query(default='', max_length=200), process: str = Query(default='', max_length=100), *, table_filters: Annotated[TableFilters, Depends()], user: CurrentUser):
    p.require_grant(user['permissions'], p.GRIND_STATS)
    data, total = worker_piecework(page, page_size, worker_name, department_scope=user['department_code'], plan_no=plan_no, product=product, process=process, table_filters=table_filters)
    return {'data': data, 'total': total}
