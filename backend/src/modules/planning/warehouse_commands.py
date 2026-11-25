"""Warehouse-only FIFO dispatch creating a pending downstream handoff."""

from database import SessionLocal
from domain.warehouse import finished_source_units, handoff_quantity, material_stock_key
from schemas.warehouse import WarehouseDispatchCreate
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from modules.errors import DomainError
from modules.organization.read_api import department_names, is_warehouse
from modules.planning.current_records import require_effective, select_current
from modules.planning.handoffs import order_context
from modules.planning.persistence import (
    DepartmentWorkOrder,
    PlanMaterialStockAllocation,
    WarehouseLot,
    WarehousePick,
)
from modules.planning.queries import load_plan
from modules.planning.snapshots import item_key
from modules.planning.warehouse_dispatch_queries import assigned_quantity
from modules.planning.warehouse_stock import (
    allocate_lots,
    lock_available_lots,
)
from modules.planning.work_order_access import (
    load_scoped_order,
    require_product_unfrozen,
)


def validate_dispatch_source(session, order, payload):
    source = session.get(DepartmentWorkOrder, payload.warehouse_order_id)
    context, _ = order_context(session, order)
    lot = session.scalar(select_current(WarehouseLot).where(
        WarehouseLot.id == payload.frozen_lot_id, WarehouseLot.product_id == order.product_id))
    if lot is not None and source is not None and item_key(source) == item_key(order):
        allocation = session.get(PlanMaterialStockAllocation, payload.material_assignment_id)
        if allocation is not None and (allocation.production_plan_id, allocation.product_id, allocation.lot_id,
            allocation.target_work_order_id, allocation.source_work_order_id) == (
            order.production_plan_id, order.product_id, lot.id, order.id, source.id):
            return source, context
    raise DomainError('stock_assignment_target', '此批库存只能出给业务划拨的目标工序', status_code=409)


def dispatch_warehouse_in_session(session, order_id, payload: WarehouseDispatchCreate, *, department_scope, actor_user_id):
    if not is_warehouse(department_scope):
        raise DomainError('warehouse_dispatch_operator', '仅仓库可以确认仓库出料', status_code=403)
    order = load_scoped_order(session, order_id, department_scope=None)
    plan = load_plan(session, order.production_plan_id, for_update=True)
    order = load_scoped_order(session, order_id, department_scope=None)
    previous = session.scalar(select(WarehousePick).where(WarehousePick.request_id == payload.request_id))
    if previous is not None:
        require_effective(previous)
        check_dispatch_retry(previous, order_id, payload, actor_user_id)
        return {'id': previous.id}
    if plan.status != 'confirmed':
        raise DomainError('warehouse_plan_closed', '仅已确认计划允许接收仓库出料', status_code=409)
    require_product_unfrozen(session, order)
    if payload.frozen_lot_id is None:
        raise DomainError('stock_assignment_required', '请先由业务划拨库存，再按批次出料', status_code=409)
    source, context = validate_dispatch_source(session, order, payload)
    key = material_stock_key(context, source.material_node_id)
    if (payload.product_id, payload.material_key) != (order.product_id, key):
        raise DomainError('warehouse_dispatch_material', '所选库存与目标工单物料不一致', status_code=403)
    lots = lock_available_lots(session, order.product_id, key, plan.id, frozen_lot_id=payload.frozen_lot_id)
    allocation = session.get(PlanMaterialStockAllocation, payload.material_assignment_id)
    if payload.quantity > assigned_quantity(session, allocation):
        raise DomainError('stock_assignment_exceeded', '出料数量超过此订单剩余划拨数量', status_code=409)
    if sum(available for lot, available in lots) < payload.quantity:
        raise DomainError('warehouse_stock_insufficient', '仓库库存不足，请刷新库存后重试', status_code=409)
    factor = finished_source_units(context, source.material_node_id) if context['departments'][order.department_node_id] == 'finished' else 1
    pick = WarehousePick(handoff_quantity=handoff_quantity(payload.quantity, factor), source_units_per_item=factor,
        material_assignment_id=allocation.id,
        frozen_lot_id=payload.frozen_lot_id,
        target_order_id=order.id, route_warehouse_order_id=source.id, product_id=order.product_id,
        material_key=key, quantity=payload.quantity, request_id=payload.request_id,
        actor_user_id=actor_user_id, note=payload.note)
    session.add(pick)
    session.flush()
    allocate_lots(session, pick, lots)
    session.flush()
    return {'id': pick.id}


def check_dispatch_retry(previous, order_id, payload, actor_user_id):
    if previous.material_assignment_id != payload.material_assignment_id:
        raise DomainError('warehouse_dispatch_request_conflict', '该提交标识已用于另一条划拨出料', status_code=409)
    if (previous.target_order_id, previous.route_warehouse_order_id, previous.quantity, previous.note, previous.actor_user_id, previous.product_id, previous.material_key, previous.frozen_lot_id) != (
        order_id, payload.warehouse_order_id, payload.quantity, payload.note, actor_user_id, payload.product_id, payload.material_key, payload.frozen_lot_id):
        raise DomainError('warehouse_dispatch_request_conflict', '该提交标识已用于其他出料', status_code=409)


def manual_stock_choices(keyword, product_id, *, department_scope):
    from modules.engineering.product_reference_api import warehouse_catalog

    if not is_warehouse(department_scope):
        raise DomainError('warehouse_manual_denied', '仅仓库可录入库存', status_code=403)
    with SessionLocal() as session:
        result = warehouse_catalog(session, keyword, product_id)
        return {'data': result['materials'], 'checkpoints': result['checkpoints'], 'finished_material_key': result['finished_material_key'], 'source_version': result['source_version'], 'source_version_value': result['source_version_value']} if product_id is not None else {
            'data': result, 'departments': [{'code': code, 'name': name} for code, name in department_names(session).items()],
        }


def record_manual_stock(payload, *, department_scope, actor_user_id):
    from modules.engineering.product_reference_api import warehouse_catalog

    if not is_warehouse(department_scope):
        raise DomainError('warehouse_manual_denied', '仅仓库可录入库存', status_code=403)
    if not payload.note.strip():
        raise DomainError('warehouse_manual_note', '无来源入库必须填写备注', path='note')
    try:
        with SessionLocal.begin() as session:
            catalog = warehouse_catalog(session, product_id=payload.product_id)
            previous = session.scalar(select(WarehouseLot).where(WarehouseLot.request_id == payload.request_id))
            if previous:
                require_effective(previous)
                if previous.warehouse_order_id is not None:
                    raise DomainError('warehouse_manual_conflict', '提交标识已用于其他入库', status_code=409)
                if (previous.product_id, previous.material_key, previous.quantity, previous.note, previous.actor_user_id, previous.stock_location, previous.finished_version,
                    previous.source_department_code, previous.processing_status, previous.source_version,
                    previous.completed_material_node_id, previous.completed_department_node_id) != (
                    payload.product_id, payload.material_key, payload.quantity, payload.note, actor_user_id, payload.stock_location, payload.finished_version,
                    payload.source_department_code, payload.processing_status, payload.source_version,
                    payload.completed_material_node_id, payload.completed_department_node_id):
                    raise DomainError('warehouse_manual_conflict', '提交标识已用于其他入库', status_code=409)
                return {'id': previous.id}
            if not department_names(session, {payload.source_department_code}):
                raise DomainError('warehouse_source_department', '请选择有效的入库部门', path='source_department_code')
            if payload.source_version != catalog['source_version']:
                raise DomainError('warehouse_version_changed', '工程版本已变化，请刷新后重新登记', status_code=409)
            checkpoint = next((row for row in catalog['checkpoints'] if
                (row['material_key'], row['material_node_id'], row['department_node_id']) ==
                (payload.material_key, payload.completed_material_node_id, payload.completed_department_node_id)), None)
            if payload.stock_location == 'transit' and checkpoint is None:
                raise DomainError('warehouse_checkpoint_required', '请选择该物料的已完成工序')
            if payload.stock_location == 'finished' and payload.finished_version != catalog['source_version']:
                raise DomainError('warehouse_finished_version_changed', '产品当前外观版本已变更，请刷新物料后重新登记成品库存', status_code=409)
            if payload.stock_location == 'finished':
                material = {'label': '成品'} if payload.material_key == catalog['finished_material_key'] else None
            else:
                material = next((item for item in catalog['materials'] if item['key'] == payload.material_key), None)
            if material is None:
                raise DomainError('warehouse_manual_material', '物料已变更，请重新选择', status_code=409)
            lot = WarehouseLot(product_id=payload.product_id, stock_location=payload.stock_location,
                source_version=catalog['source_version'], source_version_value=catalog['source_version_value'],
                completed_material_node_id=checkpoint['material_node_id'] if checkpoint else None,
                completed_department_node_id=checkpoint['department_node_id'] if checkpoint else None,
                completed_step=checkpoint['sequence'] if checkpoint else None,
                completed_department_code=checkpoint['department_code'] if checkpoint else None,
                finished_version=catalog['source_version'] if payload.stock_location == 'finished' else None,
                finished_version_value=catalog['source_version_value'] if payload.stock_location == 'finished' else '', material_key=payload.material_key,
                quantity=payload.quantity, request_id=payload.request_id, actor_user_id=actor_user_id,
                note=payload.note, product_label=catalog['product'], material_label=material['label'],
                source_department_code=payload.source_department_code, processing_status=payload.processing_status)
            session.add(lot)
            session.flush()
            return {'id': lot.id}
    except IntegrityError as exc:
        raise DomainError('warehouse_manual_conflict', '入库提交冲突，请重试', status_code=409) from exc
