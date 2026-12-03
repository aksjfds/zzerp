from typing import Literal

from authorization import CsrfUser, CurrentUser
from domain import permissions as p
from fastapi import APIRouter, Query
from modules.grinding.api import list_records, save_record
from schemas.grinding import GrindingRecord, GrindingRecordInput, GrindingRecords

router = APIRouter(prefix='/grinding', tags=['grinding'])
Kind = Literal['workers', 'processes']


@router.get('/{kind}', response_model=GrindingRecords)
def records(kind: Kind, page: int = Query(default=1, gt=0), page_size: int = Query(default=20, gt=0, le=100),
    keyword: str = Query(default='', max_length=100), enabled_only: bool = False, *, user: CurrentUser):
    p.require_grant(user['permissions'], (p.GRIND_WORKER_MANAGE if kind == 'workers' else p.GRIND_PROCESS_MANAGE), p.GRIND_ASSIGN, p.GRIND_STATS, p.REPAIR_RETURN)
    return list_records(kind, page, page_size, keyword, enabled_only, department_scope=user['department_code'])


@router.post('/{kind}', response_model=GrindingRecord)
def create_record(kind: Kind, payload: GrindingRecordInput, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.GRIND_WORKER_MANAGE if kind == 'workers' else p.GRIND_PROCESS_MANAGE)
    return save_record(kind, None, payload, department_scope=user['department_code'])


@router.put('/{kind}/{record_id}', response_model=GrindingRecord)
def update_record(kind: Kind, record_id: int, payload: GrindingRecordInput, *, user: CsrfUser):
    p.require_grant(user['permissions'], p.GRIND_WORKER_MANAGE if kind == 'workers' else p.GRIND_PROCESS_MANAGE)
    return save_record(kind, record_id, payload, department_scope=user['department_code'])
