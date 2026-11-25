from database import SessionLocal
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from modules.errors import DomainError
from modules.grinding.persistence import GrindingProcess, GrindingWorker

MODELS = {'workers': GrindingWorker, 'processes': GrindingProcess}


def require_scope(scope, *, writing=False):
    if scope != 'grinding' and (writing or scope is not None):
        raise DomainError('grinding_catalog_denied', '仅磨房可维护档案，业务账号只读', status_code=403)


def list_records(kind, page, page_size, keyword, enabled_only, *, department_scope):
    require_scope(department_scope)
    model = MODELS[kind]
    with SessionLocal() as session:
        statement = select(model)
        if keyword:
            statement = statement.where(model.name.ilike(f'%{keyword.strip()}%'))
        if enabled_only:
            statement = statement.where(model.enabled.is_(True))
        total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
        rows = session.scalars(statement.order_by(model.id).offset((page-1)*page_size).limit(page_size))
        return {'data': [{'id': row.id, 'name': row.name, 'enabled': row.enabled} for row in rows], 'total': total}


def save_record(kind, record_id, payload, *, department_scope):
    require_scope(department_scope, writing=True)
    model = MODELS[kind]
    if not payload.name.strip():
        raise DomainError('grinding_name_required', '名称不能为空', path='name')
    try:
        with SessionLocal.begin() as session:
            if record_id is None:
                row = model(name=payload.name, enabled=payload.enabled)
                session.add(row)
            else:
                row = session.scalar(select(model).where(model.id == record_id).with_for_update())
                if row is None:
                    raise DomainError('grinding_record_missing', '档案不存在', status_code=404)
                row.name, row.enabled = payload.name, payload.enabled
            session.flush()
            return {'id': row.id, 'name': row.name, 'enabled': row.enabled}
    except IntegrityError as exc:
        raise DomainError('grinding_name_conflict', '名称已存在，请使用其他名称', status_code=409) from exc
