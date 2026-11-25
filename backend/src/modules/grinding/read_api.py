from sqlalchemy import func, select

from modules.errors import DomainError
from modules.grinding.persistence import GrindingProcess, GrindingWorker


def active_name(session, kind, record_id):
    model = {'worker': GrindingWorker, 'process': GrindingProcess}[kind]
    record = session.scalar(select(model).where(model.id == record_id).with_for_update())
    if record is None or not record.enabled:
        raise DomainError('grinding_record_unavailable', '所选工人或工艺不存在或已停用，请重新选择', status_code=409)
    return record.name


def worker_page(session, worker_ids, page, page_size, keyword):
    statement = select(GrindingWorker).where(GrindingWorker.id.in_(worker_ids))
    if keyword:
        statement = statement.where(GrindingWorker.name.ilike(f'%{keyword.strip()}%'))
    total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
    records = session.scalars(statement.order_by(GrindingWorker.id).offset((page - 1) * page_size).limit(page_size))
    return {record.id: record.name for record in records}, total
