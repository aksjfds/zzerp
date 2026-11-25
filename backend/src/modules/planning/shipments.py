"""Order shipments. Only warehouse confirmation consumes finished stock."""

from collections import defaultdict

from database import SessionLocal
from domain.time import business_iso, utc_now
from domain.warehouse import finished_stock_key
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from modules.errors import DomainError
from modules.identity.read_api import usernames_by_ids
from modules.planning.current_records import select_current
from modules.planning.persistence import (
    DepartmentWorkOrder,
    PlanFinishedStockAllocation,
    ProductionPlan,
    ProductionPlanItem,
    SalesShipment,
    SalesShipmentAllocation,
    SalesShipmentItem,
    WarehouseLot,
)
from modules.planning.plan_stock import available_lot_quantities
from modules.planning.queries import load_plan

SHIPPABLE = {'confirmed', 'completed'}


def require_scope(scope, expected):
    if scope != expected:
        raise DomainError('shipment_scope', '当前账号无权处理销售出库', status_code=403)


def require_shippable(plan):
    if plan.status not in SHIPPABLE:
        raise DomainError('shipment_plan_status', '仅已确认或已完成订单可销售出库', status_code=409)


def guard_plan_shipment_history(session, plan_id, action):
    if action not in {'cancel', 'unconfirm', 'edit', 'delete'}:
        return
    query = select(SalesShipment.id).where(SalesShipment.production_plan_id == plan_id)
    if action != 'delete':
        query = query.where(SalesShipment.status != 'cancelled')
    if session.scalar(query.limit(1)) is not None:
        messages = {
            'cancel': '请先取消待出库申请，已出库订单不能取消',
            'unconfirm': '有待出库申请或已出库记录的订单不能撤回确认',
            'edit': '有待出库申请或已出库记录的订单不能编辑',
            'delete': '有销售出库历史的订单不能删除',
        }
        raise DomainError('shipment_plan_history', messages[action], status_code=409)


def order_products(session, plan_id):
    return list(session.scalars(select(ProductionPlanItem).where(
        ProductionPlanItem.production_plan_id == plan_id).order_by(ProductionPlanItem.product_id)))


def order_shipment_quantities(session, plan_id):
    rows = session.execute(select(SalesShipmentItem.product_id, SalesShipment.status, func.sum(SalesShipmentItem.quantity))
        .join(SalesShipment, SalesShipment.id == SalesShipmentItem.shipment_id)
        .where(SalesShipmentItem.production_plan_id == plan_id, SalesShipment.status != 'cancelled')
        .group_by(SalesShipmentItem.product_id, SalesShipment.status))
    return {(product, state): int(quantity) for product, state, quantity in rows}


def shipment_orders(keyword, *, department_scope):
    require_scope(department_scope, None)
    with SessionLocal() as session:
        statement = select(ProductionPlan.id, ProductionPlan.order_no).where(ProductionPlan.status.in_(SHIPPABLE))
        if keyword:
            escaped = keyword.replace('!', '!!').replace('%', '!%').replace('_', '!_')
            statement = statement.where(ProductionPlan.order_no.ilike(f'%{escaped}%', escape='!'))
        return [{'id': row.id, 'order_no': row.order_no} for row in session.execute(
            statement.order_by(ProductionPlan.id.desc()).limit(30))]


def shipment_order_items(plan_id, *, department_scope):
    require_scope(department_scope, None)
    with SessionLocal() as session:
        require_shippable(load_plan(session, plan_id))
        quantities = order_shipment_quantities(session, plan_id)
        return [product_fields(item) | {'order_quantity': item.order_quantity,
            'pending_quantity': quantities.get((item.product_id, 'pending'), 0),
            'shipped_quantity': quantities.get((item.product_id, 'shipped'), 0)}
            for item in order_products(session, plan_id)]


def product_fields(item):
    return {'product_id': item.product_id, 'product': f'{item.factory_code} · {item.product_name}',
            'version': item.source_version_value}


def shipment_lines(session, shipment_id):
    return list(session.scalars(select(SalesShipmentItem).where(
        SalesShipmentItem.shipment_id == shipment_id).order_by(SalesShipmentItem.product_id)))


def create_shipment(payload, *, department_scope, actor_user_id):
    require_scope(department_scope, None)
    try:
        with SessionLocal.begin() as session:
            plan = load_plan(session, payload.production_plan_id, for_update=True)
            requested = {item.product_id: item.quantity for item in payload.items}
            previous = session.scalar(select(SalesShipment).where(SalesShipment.request_id == payload.request_id))
            if previous is not None:
                if (previous.production_plan_id != plan.id or previous.actor_user_id != actor_user_id
                    or previous.note != payload.note
                    or requested != {line.product_id: line.quantity for line in shipment_lines(session, previous.id)}):
                    raise DomainError('shipment_request_conflict', '提交编号已经用于另一张出库申请', status_code=409)
                return {'id': previous.id}
            require_shippable(plan)
            products = {item.product_id: item for item in order_products(session, plan.id)}
            quantities = order_shipment_quantities(session, plan.id)
            for product, quantity in requested.items():
                item = products.get(product)
                if item is None:
                    raise DomainError('shipment_product', '所选产品不属于此订单', status_code=409)
                if item.freeze_note is not None:
                    raise DomainError('shipment_product_frozen', '产品已冻结，请解冻后出货', status_code=409)
                remaining = item.order_quantity - quantities.get((product, 'pending'), 0) - quantities.get((product, 'shipped'), 0)
                if quantity > remaining:
                    raise DomainError('shipment_quantity', f'{item.product_name} 本次最多可申请 {remaining} 件', status_code=409)
            shipment = SalesShipment(production_plan_id=plan.id, request_id=payload.request_id, note=payload.note, actor_user_id=actor_user_id)
            session.add(shipment)
            session.flush()
            session.add_all([SalesShipmentItem(shipment_id=shipment.id, production_plan_id=plan.id, product_id=product, quantity=quantity,
                             product_label=product_fields(products[product])['product'],
                             version_value=products[product].source_version_value)
                             for product, quantity in requested.items()])
            session.flush()
            return {'id': shipment.id}
    except IntegrityError as exc:
        if getattr(getattr(exc.orig, 'diag', None), 'constraint_name', None) != 'uq_sales_shipment_request':
            raise
        raise DomainError('shipment_request_conflict', '提交编号已经用于另一张出库申请', status_code=409) from exc


def consume_lots(quantity, ordered_lots, reserved, free, owned):
    remaining = quantity
    used = {}
    for lot in ordered_lots:
        take = min(remaining, reserved.get(lot, 0))
        if take > 0:
            used[lot] = (take, take)
            remaining -= take
    for lot in ordered_lots:
        if remaining == 0:
            break
        if lot not in owned:
            continue
        take = min(remaining, free.get(lot, 0))
        if take > 0:
            allocated, occupied = used.get(lot, (0, 0))
            used[lot] = (allocated + take, occupied)
            remaining -= take
    return used, remaining


def reserved_lot_quantities(session, plan_id, ids):
    if load_plan(session, plan_id).status != 'confirmed':
        return {}
    booked = dict(session.execute(select(PlanFinishedStockAllocation.lot_id, PlanFinishedStockAllocation.quantity)
        .where(PlanFinishedStockAllocation.production_plan_id == plan_id, PlanFinishedStockAllocation.lot_id.in_(ids))).all())
    consumed = dict(session.execute(select(SalesShipmentAllocation.lot_id, func.sum(SalesShipmentAllocation.reserved_quantity))
        .join(SalesShipment, SalesShipment.id == SalesShipmentAllocation.shipment_id)
        .where(SalesShipment.production_plan_id == plan_id, SalesShipmentAllocation.lot_id.in_(ids))
        .group_by(SalesShipmentAllocation.lot_id)).all())
    return {lot: int(quantity) - int(consumed.get(lot, 0)) for lot, quantity in booked.items()}


def allocate_shipment(session, plan, shipment):
    products = {item.product_id: item for item in order_products(session, plan.id)}
    lines = shipment_lines(session, shipment.id)
    product_ids = {line.product_id for line in lines}
    owned_orders = select(DepartmentWorkOrder.id).where(DepartmentWorkOrder.production_plan_id == plan.id)
    reserved_ids = select(PlanFinishedStockAllocation.lot_id).where(PlanFinishedStockAllocation.production_plan_id == plan.id)
    lots = list(session.scalars(select_current(WarehouseLot).where(
        WarehouseLot.stock_location == 'finished', WarehouseLot.product_id.in_(product_ids),
        or_(WarehouseLot.warehouse_order_id.in_(owned_orders), WarehouseLot.id.in_(reserved_ids)))
        .order_by(WarehouseLot.id).with_for_update()))
    ids = {lot.id for lot in lots}
    free = available_lot_quantities(session, ids)
    reserved = reserved_lot_quantities(session, plan.id, set(free))
    owned = set(session.scalars(select(WarehouseLot.id).where(
        WarehouseLot.id.in_(set(free)), WarehouseLot.warehouse_order_id.in_(owned_orders))))
    allocations = []
    for line in lines:
        product = products[line.product_id]
        if product.freeze_note is not None:
            raise DomainError('shipment_product_frozen', '产品已冻结，请解冻后出货', status_code=409)
        key = finished_stock_key(product.product_id, product.source_version)
        matches = [lot.id for lot in lots if lot.id in free and lot.product_id == product.product_id
                   and (lot.id in reserved or (lot.finished_version == product.source_version and lot.material_key == key))]
        amounts, remaining = consume_lots(line.quantity, matches, reserved, free, owned)
        if remaining:
            raise DomainError('shipment_finished_shortage', f'{product.product_name} 成品库存不足，还差 {remaining} 件', status_code=409)
        allocations.extend(SalesShipmentAllocation(shipment_id=shipment.id, product_id=line.product_id, lot_id=lot,
                            quantity=quantity, reserved_quantity=occupied) for lot, (quantity, occupied) in amounts.items())
    session.add_all(allocations)


def change_shipment(shipment_id, target, *, department_scope, actor_user_id):
    require_scope(department_scope, 'warehouse' if target == 'shipped' else None)
    with SessionLocal.begin() as session:
        plan_id = session.scalar(select(SalesShipment.production_plan_id).where(SalesShipment.id == shipment_id))
        if plan_id is None:
            raise DomainError('shipment_missing', '出库申请不存在', status_code=404)
        plan = load_plan(session, plan_id, for_update=True)
        shipment = session.get(SalesShipment, shipment_id)
        if shipment.status == target:
            return {'id': shipment.id}
        if shipment.status != 'pending':
            raise DomainError('shipment_handled', '出库申请已处理', status_code=409)
        if target == 'shipped':
            require_shippable(plan)
            allocate_shipment(session, plan, shipment)
        shipment.status = target
        shipment.handled_at = utc_now()
        shipment.handled_by = actor_user_id
        session.flush()
        return {'id': shipment.id}


def list_shipments(page, page_size, status, *, department_scope):
    if department_scope not in {None, 'warehouse'}:
        raise DomainError('shipment_scope', '仅业务与仓库可查看销售出库', status_code=403)
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        statement = select(SalesShipment, ProductionPlan.order_no).join(
            ProductionPlan, ProductionPlan.id == SalesShipment.production_plan_id)
        if status:
            statement = statement.where(SalesShipment.status == status)
        total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
        rows = session.execute(statement.order_by(SalesShipment.id.desc()).offset((page - 1) * page_size).limit(page_size)).all()
        return shipment_rows(session, rows), total


def shipment_rows(session, rows):
    if not rows:
        return []
    ids = {shipment.id for shipment, _ in rows}
    users = usernames_by_ids(session, {user for shipment, _ in rows
                           for user in (shipment.actor_user_id, shipment.handled_by) if user is not None})
    lots = defaultdict(list)
    for allocation in session.scalars(select(SalesShipmentAllocation).where(SalesShipmentAllocation.shipment_id.in_(ids))
                                     .order_by(SalesShipmentAllocation.lot_id)):
        lots[allocation.shipment_id, allocation.product_id].append(
            {'lot_id': allocation.lot_id, 'quantity': allocation.quantity})
    lines = defaultdict(list)
    for line in session.scalars(select(SalesShipmentItem).where(SalesShipmentItem.shipment_id.in_(ids))
                                .order_by(SalesShipmentItem.product_id)):
        lines[line.shipment_id].append({'product_id': line.product_id, 'product': line.product_label,
            'version': line.version_value, 'quantity': line.quantity, 'lots': lots[line.shipment_id, line.product_id]})
    return [{'id': shipment.id, 'order_no': order_no, 'status': shipment.status, 'note': shipment.note,
             'created_at': business_iso(shipment.created_at), 'handled_at': business_iso(shipment.handled_at),
             'requested_by': users[shipment.actor_user_id], 'handled_by': users.get(shipment.handled_by),
             'items': lines[shipment.id]} for shipment, order_no in rows]
