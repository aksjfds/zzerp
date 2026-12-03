from datetime import date
from typing import Annotated, Literal

from authorization import CsrfUser, CurrentUser
from domain import permissions as p
from fastapi import APIRouter, Depends, Query
from modules.department_qc.api import (
    assign_qc_material,
    inspect_material,
    issue_qc_scrap_batch,
    list_orders,
    list_qc_materials,
    qc_history,
    qc_receipts,
    qc_repair_targets,
    qc_source_origin,
    qc_worker_assignments,
    qc_worker_workload,
    qc_workers,
    receive_qc_material,
    save_qc_worker,
)
from schemas.quality import (
    QcAssignmentCreate,
    QcCommandEnvelope,
    QcInspectionCreate,
    QcListEnvelope,
    QcMaterialsEnvelope,
    QcOriginEnvelope,
    QcReceiptCreate,
    QcReceiptsEnvelope,
    QcScrapBatch,
    QcScrapBatchEnvelope,
    QcTargetsEnvelope,
    QcWorkerAssignmentsEnvelope,
    QcWorkerEnvelope,
    QcWorkerSave,
    QcWorkersEnvelope,
    QcWorkerWorkloadEnvelope,
)
from schemas.table_filters import TableFilters

from routers.department_workspace import work_order_router

router = work_order_router('qc', list_orders)


@router.get('/workers', response_model=QcWorkersEnvelope)
def worker_list(*, user: CurrentUser):
    p.require_grant(user['permissions'], p.QC_ASSIGN, p.QC_WORKER_MANAGE, p.QC_WORKER_STATS)
    return {'data': qc_workers(department_scope=user['department_code'])}


@router.post('/workers', response_model=QcWorkerEnvelope)
def worker_create(payload: QcWorkerSave, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.QC_WORKER_MANAGE)
    return {'data': save_qc_worker(None, payload, department_scope=user['department_code'])}


@router.put('/workers/{worker_id}', response_model=QcWorkerEnvelope)
def worker_update(worker_id: int, payload: QcWorkerSave, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.QC_WORKER_MANAGE)
    return {'data': save_qc_worker(worker_id, payload, department_scope=user['department_code'])}


@router.post('/handoffs/{handoff_id}/receive', response_model=QcCommandEnvelope)
def receipt_create(handoff_id: int, payload: QcReceiptCreate, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.QC_RECEIVE)
    return {'data': receive_qc_material(handoff_id, payload, department_scope=user['department_code'], actor_user_id=user['id'])}


@router.get('/receipts', response_model=QcReceiptsEnvelope)
def receipt_list(page: int = Query(default=1, gt=0), page_size: int = Query(default=50, gt=0, le=100), *, user: CurrentUser):
    p.require_grant(user['permissions'], p.MATERIAL_VIEW)
    data, total = qc_receipts(page, page_size, department_scope=user['department_code'])
    return {'data': data, 'total': total}


@router.post('/receipts/{receipt_id}/assignments', response_model=QcCommandEnvelope)
def assignment_create(receipt_id: int, payload: QcAssignmentCreate, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.QC_ASSIGN)
    return {'data': assign_qc_material(receipt_id, payload, department_scope=user['department_code'], actor_user_id=user['id'])}


@router.get('/materials', response_model=QcMaterialsEnvelope)
def qc_materials(page: int = Query(default=1, gt=0), page_size: int = Query(default=50, gt=0, le=100),
                 quality_status: Literal['good', 'scrap'] | None = None, keyword: str = Query(default='', max_length=100), plan_no: str = Query(default='', max_length=200), *, table_filters: Annotated[TableFilters, Depends()], user: CurrentUser):
    p.require_grant(user['permissions'], p.MATERIAL_VIEW)
    data, total = list_qc_materials(page, page_size, department_scope=user['department_code'], quality_status=quality_status, keyword=keyword, plan_no=plan_no, table_filters=table_filters)
    return {'data': data, 'total': total}


@router.post('/scrap-issues', response_model=QcScrapBatchEnvelope)
def qc_scrap_issues(payload: QcScrapBatch, *, user: CsrfUser):
    grants = (p.QC_SCRAP, p.QC_SCRAP_BATCH) if len(payload.items) == 1 else (p.QC_SCRAP_BATCH,)
    p.require_grant(user['permissions'], *grants)
    return {'handoff_ids': issue_qc_scrap_batch(payload, department_scope=user['department_code'],
                                                actor_user_id=user['id'])}


operations = APIRouter(prefix='/production-plans', tags=['qc'])


@operations.get("/qc/history", response_model=QcListEnvelope)
def quality_history(page: int = Query(default=1, gt=0), page_size: int = Query(default=50, gt=0, le=100), *, user: CurrentUser):
    p.require_grant(user['permissions'], p.QC_HISTORY)
    data, total = qc_history(page, page_size, department_scope=user["department_code"])
    return {"data": data, "total": total}


@operations.get('/qc/source-origin', response_model=QcOriginEnvelope)
def quality_source_origin(source_kind: Literal['handoff', 'return', 'warehouse'], source_id: int = Query(gt=0), *, user: CurrentUser):
    p.require_grant(user['permissions'], p.QC_INSPECT, p.QC_REINSPECT, p.QC_HISTORY)
    return {'data': qc_source_origin(source_kind, source_id, department_scope=user['department_code'])}


@operations.get("/qc/orders/{order_id}/targets", response_model=QcTargetsEnvelope)
def quality_targets(order_id: int, *, user: CurrentUser):
    p.require_grant(user['permissions'], p.QC_INSPECT, p.QC_REINSPECT, p.QC_REPAIR_ORIGINAL, p.QC_REPAIR_CROSS)
    return {"data": qc_repair_targets(order_id, department_scope=user["department_code"])}


@operations.post("/qc/inspections", response_model=QcCommandEnvelope)
def quality_inspection(payload: QcInspectionCreate, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.QC_INSPECT, p.QC_REINSPECT)
    return {"data": inspect_material(payload, department_scope=user["department_code"], actor_user_id=user["id"], permissions=user["permissions"])}


@router.get('/worker-workload', response_model=QcWorkerWorkloadEnvelope)
def worker_workload(page: int = Query(default=1, gt=0), page_size: int = Query(default=20, gt=0, le=100),
                    name: str = Query(default='', max_length=100), *, user: CurrentUser):
    p.require_grant(user['permissions'], p.QC_WORKER_STATS)
    data, total = qc_worker_workload(page, page_size, name, department_scope=user['department_code'])
    return {'data': data, 'total': total}


@router.get('/workers/{worker_id}/assignments', response_model=QcWorkerAssignmentsEnvelope)
def worker_assignments(worker_id: int, page: int = Query(default=1, gt=0),
                       page_size: int = Query(default=20, gt=0, le=100), plan_no: str = Query(default="", max_length=200), product: str = Query(default="", max_length=200),
                       date_from: date | None = None, date_to: date | None = None, *, table_filters: Annotated[TableFilters, Depends()], user: CurrentUser):
    p.require_grant(user['permissions'], p.QC_WORKER_STATS)
    data, total = qc_worker_assignments(worker_id, page, page_size, department_scope=user['department_code'], plan_no=plan_no, product=product, date_from=date_from, date_to=date_to, table_filters=table_filters)
    return {'data': data, 'total': total}
