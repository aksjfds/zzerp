from typing import Annotated
from urllib.parse import quote

from authorization import require_any_permission
from domain.permissions import DEPARTMENT_WORK_ORDER_VIEW, PLAN_VIEW
from fastapi import APIRouter, Depends, Response
from modules.planning.api import export_department_report, preview_department_report
from schemas.department_reports import (
    DepartmentReportFilters,
    DepartmentReportPage,
    DepartmentReportQuery,
)

ReportReader = Annotated[dict, Depends(require_any_permission(PLAN_VIEW, DEPARTMENT_WORK_ORDER_VIEW, csrf=True))]
router = APIRouter(prefix='/departments', tags=['department-reports'])


@router.post('/{department_code}/reports/query', response_model=DepartmentReportPage)
def preview(department_code: str, payload: DepartmentReportQuery, *, user: ReportReader):
    return preview_department_report(department_code, payload, department_scope=user['department_code'])


@router.post('/{department_code}/reports.xlsx')
def export(department_code: str, payload: DepartmentReportFilters, *, user: ReportReader):
    content, filename = export_department_report(department_code, payload, department_scope=user['department_code'])
    return Response(content, media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': f"attachment; filename=department-report.xlsx; filename*=UTF-8''{quote(filename)}", 'Cache-Control': 'no-store'})
