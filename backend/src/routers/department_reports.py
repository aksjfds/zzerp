from authorization import CsrfUser, production_scope
from domain import permissions as p
from fastapi import APIRouter
from modules.planning.api import export_department_report, preview_department_report
from schemas.department_reports import (
    DepartmentReportFilters,
    DepartmentReportPage,
    DepartmentReportQuery,
)

from routers.report_download import report_download

router = APIRouter(prefix='/departments', tags=['department-reports'])


@router.post('/{department_code}/reports/query', response_model=DepartmentReportPage)
def preview(department_code: str, payload: DepartmentReportQuery, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.REPORT_PERMISSIONS[payload.report_type][0])
    return preview_department_report(department_code, payload, department_scope=production_scope(user))


@router.post('/{department_code}/reports.xlsx')
def export(department_code: str, payload: DepartmentReportFilters, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.REPORT_PERMISSIONS[payload.report_type][1], p.PLAN_REPORT)
    content, filename = export_department_report(department_code, payload, department_scope=production_scope(user))
    return report_download(content, filename, 'department-report.xlsx')
