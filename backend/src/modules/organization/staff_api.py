"""Staff and processes attached to a production location."""

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from database import SessionLocal
from domain.production_scope import execution_scope, workshop_scope
from modules.errors import DomainError
from modules.organization.persistence import ExecutionTarget, ProductionWorkshop, WorkshopProcess, WorkshopWorker
from modules.organization.read_api import assignment_workshops

MODELS = {'workers': WorkshopWorker, 'processes': WorkshopProcess}


def staff_page(session, kind, page, page_size, keyword='', enabled_only=False, *, scope=None,
               workshop_code=None, worker_ids=None, department=None, location_kind=None, workshop_codes=None, execution_targets=None):
    model = MODELS[kind]
    query = select(model, ProductionWorkshop.name.label('workshop_name')).join(ProductionWorkshop, ProductionWorkshop.code == model.workshop_code)
    if scope is not None or department:
        query = query.where(ProductionWorkshop.department_code == (scope or department))
    if location_kind:
        query = query.where(ProductionWorkshop.kind == location_kind)
    allowed = workshop_scope(scope)
    if allowed is not None:
        query = query.where(model.workshop_code.in_(allowed))
    if execution_targets is not None:
        query = query.where(model.workshop_code.in_(select(ExecutionTarget.workshop_code).where(ExecutionTarget.code.in_(execution_targets))))
    if workshop_codes is not None:
        query = query.where(model.workshop_code.in_(workshop_codes))
    if workshop_code:
        query = query.where(model.workshop_code == workshop_code)
    if keyword.strip():
        query = query.where(model.name.icontains(keyword.strip(), autoescape=True))
    if enabled_only:
        query = query.where(model.enabled.is_(True), ProductionWorkshop.enabled.is_(True))
    if worker_ids is not None:
        query = query.where(model.id.in_(worker_ids))
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    records = session.execute(query.order_by(model.id).offset((page - 1) * page_size).limit(page_size))
    return [staff_row(record, name) for record, name in records], total


def staff_row(record, workshop_name):
    return {'id': record.id, 'name': record.name, 'enabled': record.enabled,
            'workshop_code': record.workshop_code, 'workshop_name': workshop_name}


def list_staff(kind, page, page_size, keyword, enabled_only, *, scope, workshop_code, execution_target, record_id):
    with SessionLocal() as session:
        codes = None
        if execution_target is not None:
            targets = execution_scope(scope)
            if targets is not None and execution_target not in targets:
                return {'data': [], 'total': 0}
            choices = assignment_workshops(session, execution_target, workshop_scope(scope))
            codes = [item['code'] for item in choices]
        data, total = staff_page(session, kind, page, page_size, keyword, enabled_only, scope=scope,
            workshop_code=workshop_code, workshop_codes=codes, worker_ids=[record_id] if record_id is not None else None)
        return {'data': data, 'total': total}


def save_staff(kind, record_id, payload, *, scope, location_kind=None):
    model = MODELS[kind]
    try:
        with SessionLocal.begin() as session:
            workshop = session.get(ProductionWorkshop, payload.workshop_code)
            allowed = workshop_scope(scope)
            if (workshop is None or workshop.department_code != scope or not workshop.enabled
                or (allowed is not None and workshop.code not in allowed)
                or (location_kind and workshop.kind != location_kind)):
                raise DomainError('staff_workshop_denied', '无权维护此地点的工人或工艺', status_code=403)
            if record_id is None:
                row = model(workshop_code=workshop.code)
                session.add(row)
            else:
                row = session.get(model, record_id, with_for_update=True)
                if row is None or row.workshop_code != workshop.code:
                    raise DomainError('staff_record_denied', '档案不属于此地点', status_code=403)
            row.name, row.enabled = payload.name, payload.enabled
            session.flush()
            return staff_row(row, workshop.name)
    except IntegrityError as exc:
        raise DomainError('staff_name_conflict', '此地点已有同名档案', status_code=409) from exc


def active_staff_name(session, kind, record_id, workshop_code=None, *, scope=None, allowed_codes=None):
    row = session.get(MODELS[kind], record_id, with_for_update=True)
    shop = session.get(ProductionWorkshop, row.workshop_code) if row is not None else None
    allowed = workshop_scope(scope)
    if (row is None or not row.enabled or shop is None or not shop.enabled
        or (workshop_code is not None and row.workshop_code != workshop_code)
        or (allowed_codes is not None and shop.code not in allowed_codes)
        or (scope is not None and shop.department_code != scope)
        or (allowed is not None and shop.code not in allowed)):
        raise DomainError('staff_record_unavailable', '所选工人或工艺已停用或不属于授权地点', status_code=409)
    return row.name


def workshop_worker_ids(scope):
    shops = workshop_scope(scope)
    return select(WorkshopWorker.id).where(WorkshopWorker.workshop_code.in_(shops)) if shops is not None else None


def worker_page(session, worker_ids, page, page_size, keyword, *, scope=None):
    rows, total = staff_page(session, 'workers', page, page_size, keyword, scope=scope, worker_ids=worker_ids)
    return {row['id']: row['name'] for row in rows}, total
