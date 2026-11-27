from fastapi import APIRouter, Query
from modules.department_grinding.api import (
    create_assignment,
    list_orders,
    worker_piecework,
)
from schemas.planning import GrindingAssignmentCreate, GrindingAssignmentEnvelope
from schemas.quality import WorkerEnvelope

from routers.department_workspace import (
    MovementOperator,
    WorkOrderReader,
    work_order_router,
)

router = work_order_router('grinding', list_orders)


operations = APIRouter(prefix='/production-plans', tags=['grinding'])


@operations.post('/department-work-orders/{order_id}/assignments', response_model=GrindingAssignmentEnvelope)
def grinding_assignment_create(order_id: int, payload: GrindingAssignmentCreate, *, user: MovementOperator):
    return {'data': create_assignment(order_id, payload, department_scope=user['department_code'], actor_user_id=user['id'])}


@operations.get('/piecework/workers', response_model=WorkerEnvelope)
def piecework_workers(page: int = Query(default=1, gt=0), page_size: int = Query(default=20, gt=0, le=50), worker_name: str | None = Query(default=None, max_length=100), plan_no: str = Query(default='', max_length=200), product: str = Query(default='', max_length=200), process: str = Query(default='', max_length=100), *, user: WorkOrderReader):
    data, total = worker_piecework(page, page_size, worker_name, department_scope=user['department_code'], plan_no=plan_no, product=product, process=process)
    return {'data': data, 'total': total}
