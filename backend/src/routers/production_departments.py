from fastapi import APIRouter

from authorization import CurrentUser
from domain import permissions as p
from modules.organization.api import list_departments
from schemas.organization import DepartmentResponse


router = APIRouter(prefix="/production-departments", tags=["production-departments"])


@router.get("", response_model=list[DepartmentResponse])
def department_list(user: CurrentUser):
    p.require_grant(user['permissions'], p.PRODUCT_VIEW, p.PLAN_VIEW, p.PLAN_PROGRESS, p.DEPARTMENT_WORK_ORDER_VIEW,
                    p.HANDOFF_VIEW, p.HISTORY_VIEW, p.MATERIAL_VIEW, p.TODO_VIEW, p.STOCK_VIEW,
                    p.LEDGER_VIEW, p.REQUEST_VIEW, p.QC_HISTORY, p.QC_WORKER_MANAGE, p.QC_WORKER_STATS,
                    p.GRIND_STATS, p.GRIND_WORKER_MANAGE, p.GRIND_PROCESS_MANAGE, p.OUTSOURCE_VIEW)
    return list_departments(user["department_code"])
