from typing import Annotated, Literal

from authorization import require_any_permission
from domain.permissions import (
    DEPARTMENT_WORK_ORDER_OPERATE,
    DEPARTMENT_WORK_ORDER_VIEW,
    PLAN_VIEW,
)
from fastapi import APIRouter, Depends, Query
from modules.grinding.api import list_records, save_record
from schemas.grinding import GrindingRecord, GrindingRecordInput, GrindingRecords

router = APIRouter(prefix='/grinding', tags=['grinding'])
Reader = Annotated[dict, Depends(require_any_permission(DEPARTMENT_WORK_ORDER_VIEW, PLAN_VIEW))]
Writer = Annotated[dict, Depends(require_any_permission(DEPARTMENT_WORK_ORDER_OPERATE, csrf=True))]
Kind = Literal['workers', 'processes']


@router.get('/{kind}', response_model=GrindingRecords)
def records(kind: Kind, page: int = Query(default=1, gt=0), page_size: int = Query(default=20, gt=0, le=100),
    keyword: str = Query(default='', max_length=100), enabled_only: bool = False, *, user: Reader):
    return list_records(kind, page, page_size, keyword, enabled_only, department_scope=user['department_code'])


@router.post('/{kind}', response_model=GrindingRecord)
def create_record(kind: Kind, payload: GrindingRecordInput, *, user: Writer):
    return save_record(kind, None, payload, department_scope=user['department_code'])


@router.put('/{kind}/{record_id}', response_model=GrindingRecord)
def update_record(kind: Kind, record_id: int, payload: GrindingRecordInput, *, user: Writer):
    return save_record(kind, record_id, payload, department_scope=user['department_code'])
