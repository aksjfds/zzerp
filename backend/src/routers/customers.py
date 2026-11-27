from typing import Annotated

from authorization import require_any_permission
from domain.permissions import PLAN_VIEW, PRODUCT_VIEW
from fastapi import APIRouter, Depends, Query
from modules.sales.api import list_customers
from schemas.customers import CustomerListEnvelope

CustomerReader = Annotated[dict, Depends(require_any_permission(PRODUCT_VIEW, PLAN_VIEW, 'order:view'))]

router = APIRouter(prefix="/customers", tags=["customers"])


@router.get("", response_model=CustomerListEnvelope)
def customer_list(
    keyword: str | None = Query(default=None, max_length=200),
    *, _user: CustomerReader,
):
    return {"data": list_customers(keyword)}
