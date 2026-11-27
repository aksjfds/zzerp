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
from modules.planning.issue_limits import plan_output_remaining
from modules.planning.persistence import (
    DepartmentWorkOrder,
    WarehouseLot,
    WarehousePick,
)
from modules.planning.queries import load_plan
from modules.planning.snapshots import item_key
from modules.planning.warehouse_dispatch_queries import route_targets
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
        targets = route_targets(session, lot, order.production_plan_id)
        if any(row['target_order_id'] == order.id and row['warehouse_order_id'] == source.id for row in targets):
            return source, context
    raise DomainError('warehouse_route_target', '请选择同版本计划中仓库节点的合法直接下游', status_code=409)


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
        raise DomainError('warehouse_lot_required', '请选择出料库存', status_code=409)
    source, context = validate_dispatch_source(session, order, payload)
    if context['departments'][source.department_node_id] == 'purchase' and payload.quantity > plan_output_remaining(session, source, 'purchase', exclude_request_id=payload.request_id):
        raise DomainError('plan_output_exceeded', '外购工单累计出料不能超过计划数', status_code=409)
    key = material_stock_key(context, source.material_node_id)
    if (payload.product_id, payload.material_key) != (order.product_id, key):
        raise DomainError('warehouse_dispatch_material', '所选库存与目标工单物料不一致', status_code=403)
    lots = lock_available_lots(session, order.product_id, key, frozen_lot_id=payload.frozen_lot_id, exclude_request_id=payload.request_id)
    if sum(available for lot, available in lots) < payload.quantity:
        raise DomainError('warehouse_stock_insufficient', '仓库库存不足，请刷新库存后重试', status_code=409)
    factor = finished_source_units(context, source.material_node_id) if context['departments'][order.department_node_id] == 'finished' else 1
    pick = WarehousePick(handoff_quantity=handoff_quantity(payload.quantity, factor), source_units_per_item=factor,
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
    if (previous.target_order_id, previous.route_warehouse_order_id, previous.quantity, previous.note, previous.actor_user_id, previous.product_id, previous.material_key, previous.frozen_lot_id) != (
        order_id, payload.warehouse_order_id, payload.quantity, payload.note, actor_user_id, payload.product_id, payload.material_key, payload.frozen_lot_id):
        raise DomainError('warehouse_dispatch_request_conflict', '该提交标识已用于其他出料', status_code=409)


def manual_stock_choices(keyword, product_id, *, department_scope, version=None):
    from modules.engineering.product_reference_api import warehouse_catalog

    if not is_warehouse(department_scope):
        raise DomainError('warehouse_manual_denied', '仅仓库可录入库存', status_code=403)
    with SessionLocal() as session:
        if version is not None and product_id is None:
            raise DomainError('warehouse_product_required', '请先选择产品')
        result = warehouse_catalog(session, keyword, product_id, version=version)
        common = {'departments': [{'code': code, 'name': name} for code, name in department_names(session).items()]}
        return common | ({'data': result['materials'], 'checkpoints': result['checkpoints'], 'versions': result['versions'],
            'finished_material_key': result['finished_material_key'], 'version': result['version'],
            'version_value': result['version_value']} if product_id is not None else {'data': result})


def record_manual_stock(payload, *, department_scope, actor_user_id):
    from modules.engineering.product_reference_api import warehouse_catalog

    if not is_warehouse(department_scope):
        raise DomainError('warehouse_manual_denied', '仅仓库可录入库存', status_code=403)
    if not payload.note.strip():
        raise DomainError('warehouse_manual_note', '无来源入库必须填写备注', path='note')
    try:
        with SessionLocal.begin() as session:
            catalog = warehouse_catalog(session, product_id=payload.product_id, version=payload.version)
            previous = session.scalar(select(WarehouseLot).where(WarehouseLot.request_id == payload.request_id))
            if previous:
                require_effective(previous)
                if previous.warehouse_order_id is not None:
                    raise DomainError('warehouse_manual_conflict', '提交标识已用于其他入库', status_code=409)
                if (previous.product_id, previous.material_key, previous.quantity, previous.note, previous.actor_user_id, previous.stock_location, previous.finished_version,
                    previous.processing_status, previous.version,
                    previous.completed_material_node_id, previous.completed_department_node_id) != (
                    payload.product_id, payload.material_key, payload.quantity, payload.note, actor_user_id, payload.stock_location, payload.finished_version,
                    payload.processing_status, payload.version,
                    payload.completed_material_node_id, payload.completed_department_node_id):
                    raise DomainError('warehouse_manual_conflict', '提交标识已用于其他入库', status_code=409)
                return {'id': previous.id}
            checkpoint = next((row for row in catalog['checkpoints'] if
                (row['material_key'], row['material_node_id'], row['department_node_id']) ==
                (payload.material_key, payload.completed_material_node_id, payload.completed_department_node_id)), None)
            if payload.stock_location != 'finished' and checkpoint is None:
                raise DomainError('warehouse_checkpoint_required', '请选择该版本物料对应的来源部门')
            if payload.stock_location == 'finished':
                material = {'label': '成品'} if payload.material_key == catalog['finished_material_key'] else None
            else:
                material = next((item for item in catalog['materials'] if item['key'] == payload.material_key), None)
            if material is None:
                raise DomainError('warehouse_manual_material', '物料已变更，请重新选择', status_code=409)
            lot = WarehouseLot(product_id=payload.product_id, stock_location=payload.stock_location,
                version=catalog['version'], version_value=catalog['version_value'],
                completed_material_node_id=checkpoint['material_node_id'] if checkpoint else None,
                completed_department_node_id=checkpoint['department_node_id'] if checkpoint else None,
                completed_department_code=checkpoint['department_code'] if checkpoint else None,
                finished_version=catalog['version'] if payload.stock_location == 'finished' else None,
                finished_version_value=catalog['version_value'] if payload.stock_location == 'finished' else '', material_key=payload.material_key,
                quantity=payload.quantity, request_id=payload.request_id, actor_user_id=actor_user_id,
                note=payload.note, product_label=catalog['product'], material_label=material['label'],
                source_department_code=checkpoint['department_code'] if checkpoint else None, processing_status=payload.processing_status)
            session.add(lot)
            session.flush()
            return {'id': lot.id}
    except IntegrityError as exc:
        raise DomainError('warehouse_manual_conflict', '入库提交冲突，请重试', status_code=409) from exc
