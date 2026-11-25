"""QC-held balances and atomic batch issues to the scrap warehouse."""

from database import SessionLocal
from schemas.planning import DepartmentMovementCreate
from sqlalchemy import case, func, or_, select

from modules.errors import DomainError
from modules.planning.current_records import select_current
from modules.planning.handoff_documents import create_movement_handoff_in_session
from modules.planning.persistence import (
    DepartmentWorkOrder,
    DepartmentWorkOrderMovement,
    ProductionPlan,
    QcInspection,
)
from modules.planning.snapshots import order_department_filter
from modules.planning.work_orders import serialize_work_orders


def list_qc_materials(page, page_size, *, department_scope):
    if department_scope not in {None, 'qc'}:
        raise DomainError('qc_material_access_denied', '只能查看所属部门物料', status_code=403)
    order = DepartmentWorkOrder
    movement = DepartmentWorkOrderMovement
    inspected = select_current(QcInspection.work_order_id, func.sum(QcInspection.good_quantity).label('good'),
        func.sum(QcInspection.scrap_quantity).label('scrap')).group_by(QcInspection.work_order_id).subquery()
    issued = select_current(movement.work_order_id,
        func.sum(case((movement.quality_status == 'good', movement.quantity), else_=0)).label('good'),
        func.sum(case((movement.quality_status == 'scrap', movement.quantity), else_=0)).label('scrap')
        ).where(movement.direction == 'issue').group_by(movement.work_order_id).subquery()
    good = inspected.c.good - func.coalesce(issued.c.good, 0)
    scrap = inspected.c.scrap - func.coalesce(issued.c.scrap, 0)
    statement = select(order, ProductionPlan, good, scrap).select_from(order).join(
        ProductionPlan, ProductionPlan.id == order.production_plan_id
    ).join(inspected, inspected.c.work_order_id == order.id).outerjoin(
        issued, issued.c.work_order_id == order.id
    ).where(ProductionPlan.confirmed_at.is_not(None), ProductionPlan.status != 'draft',
            order_department_filter('qc'), or_(good > 0, scrap > 0))
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
        rows = session.execute(statement.order_by(order.id.desc()).offset((page - 1) * page_size).limit(page_size)).all()
        work_orders = serialize_work_orders(session, [(row[0], row[1]) for row in rows],
                                            include_components=False, include_assignments=False)
        return [{'order': work_order, 'available_good': str(max(int(row[2]), 0)),
                 'available_scrap': str(max(int(row[3]), 0))}
                for row, work_order in zip(rows, work_orders, strict=True)], total


def issue_qc_scrap_batch(payload, *, department_scope, actor_user_id):
    if department_scope != 'qc':
        raise DomainError('qc_operator_required', '仅 QC 部门可以批量报废出料', status_code=403)
    order = DepartmentWorkOrder
    ids = {item.order_id for item in payload.items}
    with SessionLocal.begin() as session:
        scoped = dict(session.execute(select(order.id, order.production_plan_id).where(
            order.id.in_(ids), order_department_filter('qc'))).all())
        if scoped.keys() != ids:
            raise DomainError('qc_batch_scope', '所选工单不存在或不属于 QC 部门', status_code=403)
        session.scalars(select(ProductionPlan).where(ProductionPlan.id.in_(set(scoped.values())))
                        .order_by(ProductionPlan.id).with_for_update()).all()
        handoff_ids = []
        for item in payload.items:
            document = create_movement_handoff_in_session(session, item.order_id, DepartmentMovementCreate(
                direction='issue', quality_status='scrap', quantity=item.quantity, note=payload.note,
                request_id=item.request_id), department_scope=department_scope, actor_user_id=actor_user_id)
            handoff_ids.append(document['id'])
        return handoff_ids
