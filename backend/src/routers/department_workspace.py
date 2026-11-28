from collections.abc import Callable
from datetime import date
from typing import Annotated

from authorization import require_any_permission
from domain.permissions import (
    DEPARTMENT_WORK_ORDER_OPERATE,
    DEPARTMENT_WORK_ORDER_VIEW,
    PLAN_VIEW,
)
from fastapi import APIRouter, Depends, Query
from schemas.planning import DepartmentWorkOrderListEnvelope
from schemas.table_filters import TableFilters

WorkOrderReader = Annotated[dict, Depends(require_any_permission(PLAN_VIEW, DEPARTMENT_WORK_ORDER_VIEW))]
MovementOperator = Annotated[dict, Depends(require_any_permission(DEPARTMENT_WORK_ORDER_OPERATE, csrf=True))]


def work_order_router(code: str, list_orders: Callable) -> APIRouter:
    router = APIRouter(prefix=f'/departments/{code}', tags=[code])

    @router.get('/work-orders', response_model=DepartmentWorkOrderListEnvelope)
    def work_orders(
        page: int = Query(default=1, gt=0),
        page_size: int = Query(default=50, gt=0, le=200),
        plan_no: str | None = Query(default=None, max_length=200),
        product_keyword: str | None = Query(default=None, max_length=200),
        date_from: date | None = None, date_to: date | None = None,
        *, table_filters: Annotated[TableFilters, Depends()], user: WorkOrderReader,
    ):
        data, total = list_orders(page, page_size, department_scope=user['department_code'],
                                  plan_no=plan_no, product_keyword=product_keyword, date_from=date_from, date_to=date_to, table_filters=table_filters)
        return {'data': data, 'total': total}

    return router
