"""Department requests become warehouse-owned handoffs only after warehouse action."""

from uuid import NAMESPACE_URL, uuid5

from database import SessionLocal
from domain.time import business_iso, utc_now
from query_filters import time_ordering
from schemas.warehouse import WarehouseDispatchCreate
from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError

from modules.errors import DomainError
from modules.organization.read_api import department_names
from modules.planning.current_records import select_current
from modules.planning.handoff_documents import create_warehouse_handoff_in_session
from modules.planning.handoff_lifecycle import handoff_number
from modules.planning.persistence import (
    DepartmentHandoffTicket,
    DepartmentWorkOrder,
    MaterialRequest,
    ProductionPlan,
    WarehouseLot,
)
from modules.planning.queries import load_plan
from modules.planning.snapshots import material_labels
from modules.planning.warehouse_dispatch_queries import route_targets
from modules.planning.work_order_access import load_scoped_order
from modules.planning.workbench_inventory import require_production_scope


def request_target(session, order, lot_id, warehouse_order_id, quantity):
    lot = session.scalar(select_current(WarehouseLot).where(WarehouseLot.id == lot_id))
    if lot is None:
        raise DomainError('warehouse_stock_insufficient', '所选库存已失效或无库存，请刷新库存后重试', status_code=409)
    choices = route_targets(session, lot, order.production_plan_id) if lot.stock_location == 'transit' else []
    target = next((target for target in choices if target['target_order_id'] == order.id
                   and target['warehouse_order_id'] == warehouse_order_id), None)
    if target is None:
        raise DomainError('material_request_target', '库存版本、加工状态或收料部门与计划不匹配，或产品已冻结', status_code=409)
    available = int(target['available_quantity']) * target['source_units_per_item']
    if available <= 0:
        raise DomainError('warehouse_stock_insufficient', '所选库存已无可用数量，请刷新库存后重试', status_code=409)
    if quantity > available:
        raise DomainError('material_request_quantity', f'仓库库存不足，当前可用 {available}，申请数量 {quantity}，请刷新库存后重试', status_code=409)
    return lot


def create_material_request(payload, *, department_scope, actor_user_id):
    require_production_scope(department_scope)
    try:
        with SessionLocal.begin() as session:
            order = load_scoped_order(session, payload.work_order_id, department_scope)
            load_plan(session, order.production_plan_id, for_update=True)
            order = load_scoped_order(session, payload.work_order_id, department_scope)
            previous = session.scalar(select(MaterialRequest).where(MaterialRequest.request_id == payload.request_id))
            if previous is not None:
                if any(getattr(previous, key) != value for key, value in payload.model_dump().items()) or previous.actor_user_id != actor_user_id or previous.department_code != department_scope:
                    raise DomainError('material_request_retry', '此提交标识已用于其他领料申请', status_code=409)
                return {'id': previous.id}
            request_target(session, order, payload.lot_id, payload.warehouse_order_id, payload.quantity)
            row = MaterialRequest(**payload.model_dump(), department_code=department_scope, actor_user_id=actor_user_id)
            session.add(row)
            session.flush()
            return {'id': row.id}
    except IntegrityError as exc:
        raise DomainError('material_request_conflict', '领料申请提交冲突，请刷新后重试', status_code=409) from exc


def act_material_request(request_id, payload, *, department_scope, actor_user_id):
    with SessionLocal.begin() as session:
        seed = session.get(MaterialRequest, request_id)
        if seed is None:
            raise DomainError('material_request_missing', '领料申请不存在', status_code=404)
        order = session.get(DepartmentWorkOrder, seed.work_order_id)
        if order is None:
            raise DomainError('material_request_missing', '申请关联工单已变化，请刷新后重试', status_code=409)
        load_plan(session, order.production_plan_id, for_update=True)
        row = session.scalar(select(MaterialRequest).where(MaterialRequest.id == request_id).with_for_update().execution_options(populate_existing=True))
        if row is None:
            raise DomainError('material_request_missing', '申请已随计划变更失效，请刷新后重试', status_code=409)
        if (payload.action == 'cancel' and department_scope != row.department_code) or (payload.action != 'cancel' and department_scope != 'warehouse'):
            raise DomainError('material_request_operator', '只能取消本部门申请，或由仓库处理申请', status_code=403)
        target_status = {'ticket': 'ticketed', 'reject': 'rejected', 'cancel': 'cancelled'}[payload.action]
        if row.status == target_status and row.handled_by == actor_user_id and row.handling_note == payload.note:
            return {'id': row.id, 'handoff_id': row.handoff_id}
        if row.status != 'pending' or row.revision != payload.expected_revision:
            raise DomainError('material_request_changed', '申请已处理或已变化，请刷新后重试', status_code=409)
        if payload.action == 'ticket':
            lot = request_target(session, order, row.lot_id, row.warehouse_order_id, row.quantity)
            result = create_warehouse_handoff_in_session(session, row.work_order_id,
                WarehouseDispatchCreate(product_id=lot.product_id, material_key=lot.material_key,
                    frozen_lot_id=lot.id, warehouse_order_id=row.warehouse_order_id, quantity=row.quantity,
                    request_id=uuid5(NAMESPACE_URL, f'zzerp:material-request:{row.request_id}'),
                    note=f'领料申请 #{row.id}'),
                actor_user_id=actor_user_id)
            row.handoff_id = result['id']
        row.status, row.handled_at, row.handled_by = target_status, utc_now(), actor_user_id
        row.handling_note = payload.note
        row.revision += 1
        session.flush()
        return {'id': row.id, 'handoff_id': row.handoff_id}


def list_material_requests(page, page_size, *, department_scope, table_filters=None):
    if department_scope is None:
        raise DomainError('material_request_scope', '请使用所属部门账号', status_code=403)
    with SessionLocal() as session:
        query = select(MaterialRequest, ProductionPlan).join(DepartmentWorkOrder,
            DepartmentWorkOrder.id == MaterialRequest.work_order_id).join(ProductionPlan, ProductionPlan.id == DepartmentWorkOrder.production_plan_id)
        if department_scope == 'warehouse':
            query = query.where(MaterialRequest.status == 'pending')
        else:
            query = query.where(MaterialRequest.department_code == department_scope)
        total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
        rows = session.execute(query.order_by(case((MaterialRequest.status == 'pending', 0), else_=1),
            *time_ordering(table_filters, {'created_at': MaterialRequest.created_at}, (MaterialRequest.id.desc(),)))
            .offset((page - 1) * page_size).limit(page_size)).all()
        labels = material_labels(session, {row.work_order_id for row, _ in rows})
        names = department_names(session)
        tickets = {ticket.id: ticket for ticket in session.scalars(select(DepartmentHandoffTicket).where(
            DepartmentHandoffTicket.id.in_({row.handoff_id for row, _ in rows if row.handoff_id})))}
        return [{'id': row.id, 'revision': row.revision, 'status': row.status,
            'plan_no': plan.plan_no, 'department': names[row.department_code],
            'product': f"{labels[row.work_order_id]['factory_code']} · {labels[row.work_order_id]['product_name']}",
            'material': labels[row.work_order_id]['material_name'], 'material_no': labels[row.work_order_id]['material_no'], 'version_value': labels[row.work_order_id]['version_value'],
            'quantity': str(row.quantity), 'note': row.note, 'handling_note': row.handling_note,
            'created_at': business_iso(row.created_at), 'handled_at': business_iso(row.handled_at),
            'handoff_id': row.handoff_id, 'ticket_no': handoff_number(row.handoff_id) if row.handoff_id else None,
            'ticket_status': tickets[row.handoff_id].status if row.handoff_id else None} for row, plan in rows], total
