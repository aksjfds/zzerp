from typing import Literal

from authorization import CsrfUser, CurrentUser, production_scope
from domain import permissions as p
from fastapi import APIRouter, Query
from modules.organization.api import list_staff, save_staff
from schemas.workshop_catalog import WorkshopRecord, WorkshopRecordInput, WorkshopRecords

router = APIRouter(prefix='/workshop-catalog', tags=['workshop-catalog'])
Kind = Literal['workers', 'processes']


@router.get('/{kind}', response_model=WorkshopRecords)
def records(kind: Kind, page: int = Query(default=1, gt=0), page_size: int = Query(default=20, gt=0, le=100),
    keyword: str = Query(default='', max_length=100), enabled_only: bool = False, workshop_code: str | None = None,
    execution_target: str | None = None, record_id: int | None = Query(default=None, gt=0), *, user: CurrentUser):
    p.require_grant(user['permissions'], (p.GRIND_WORKER_MANAGE if kind == 'workers' else p.GRIND_PROCESS_MANAGE), p.GRIND_ASSIGN, p.QC_ASSIGN, p.GRIND_STATS, p.REPAIR_RETURN)
    return list_staff(kind, page, page_size, keyword, enabled_only, scope=production_scope(user),
        workshop_code=workshop_code, execution_target=execution_target, record_id=record_id)


@router.post('/{kind}', response_model=WorkshopRecord)
def create_record(kind: Kind, payload: WorkshopRecordInput, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.GRIND_WORKER_MANAGE if kind == 'workers' else p.GRIND_PROCESS_MANAGE)
    return save_staff(kind, None, payload, scope=production_scope(user))


@router.put('/{kind}/{record_id}', response_model=WorkshopRecord)
def update_record(kind: Kind, record_id: int, payload: WorkshopRecordInput, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.GRIND_WORKER_MANAGE if kind == 'workers' else p.GRIND_PROCESS_MANAGE)
    return save_staff(kind, record_id, payload, scope=production_scope(user))
