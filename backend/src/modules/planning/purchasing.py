"""Warehouse-managed purchases attached to unchanged purchase route nodes."""

from database import SessionLocal
from domain.time import BUSINESS_TIMEZONE
from domain.warehouse import material_stock_key
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from modules.errors import DomainError
from modules.identity.read_api import usernames_by_ids
from modules.planning.current_records import require_effective, select_current
from modules.planning.handoffs import order_context
from modules.planning.material_search import matching_material_orders
from modules.planning.persistence import (
    DepartmentWorkOrder,
    ProductionPlan,
    PurchaseOrder,
    PurchaseReceipt,
    WarehouseLot,
)
from modules.planning.plan_design import order_department_filter
from modules.planning.queries import load_plan
from modules.planning.stock_metadata import stock_metadata
from modules.planning.warehouse_stock import lot_balances
from modules.planning.work_order_access import load_scoped_order, require_execution_target
from domain.production_scope import execution_scope
from modules.planning.work_orders import list_work_orders, serialize_work_orders


def require_purchase_scope(department_scope, *, writing=False):
    if department_scope != 'warehouse' and (writing or department_scope is not None):
        raise DomainError('purchase_operator_denied', '采购、采购到料及外购出料由仓库负责，业务只读', status_code=403)


    if writing:
        require_execution_target(department_scope, 'purchase')


def locked_purchase_order(session, work_order_id):
    order = load_scoped_order(session, work_order_id, 'purchase')
    plan = load_plan(session, order.production_plan_id, for_update=True)
    return order, plan


def require_open_purchase(plan, *, receiving=False):
    if plan.status != 'confirmed' and not (receiving and plan.status == 'completed'):
        raise DomainError('purchase_plan_closed', '仅已确认计划可新增采购；已完成计划只可登记已有采购到料', status_code=409)


def check_purchase_retry(previous, values):
    require_effective(previous)
    if any(getattr(previous, key) != value for key, value in values.items()):
        raise DomainError('purchase_request_conflict', '此提交标识已用于其他采购操作', status_code=409)
    return {'id': previous.id}


def create_purchase(work_order_id, payload, *, department_scope, actor_user_id):
    require_purchase_scope(department_scope, writing=True)
    values = payload.model_dump() | {'work_order_id': work_order_id, 'actor_user_id': actor_user_id}
    try:
        with SessionLocal.begin() as session:
            order, plan = locked_purchase_order(session, work_order_id)
            previous = session.scalar(select(PurchaseOrder).where(PurchaseOrder.request_id == payload.request_id))
            if previous is not None:
                return check_purchase_retry(previous, values)
            require_open_purchase(plan)
            if order.plan_quantity == 0:
                raise DomainError('purchase_quantity_invalid', '此工单没有有效采购需求', status_code=409)
            row = PurchaseOrder(**values)
            session.add(row)
            session.flush()
            return {'id': row.id}
    except IntegrityError as exc:
        raise DomainError('purchase_conflict', '采购提交冲突，请刷新后重试', status_code=409) from exc


def receive_purchase(purchase_id, payload, *, department_scope, actor_user_id):
    require_purchase_scope(department_scope, writing=True)
    values = payload.model_dump() | {'purchase_order_id': purchase_id, 'actor_user_id': actor_user_id}
    try:
        with SessionLocal.begin() as session:
            purchase = session.get(PurchaseOrder, purchase_id)
            if purchase is None:
                raise DomainError('purchase_missing', '采购记录不存在', status_code=404)
            order, plan = locked_purchase_order(session, purchase.work_order_id)
            purchase = session.scalar(select(PurchaseOrder).where(PurchaseOrder.id == purchase_id).with_for_update()
                .execution_options(populate_existing=True))
            require_effective(purchase)
            previous = session.scalar(select(PurchaseReceipt).where(PurchaseReceipt.request_id == payload.request_id))
            if previous is not None:
                return check_purchase_retry(previous, values)
            require_open_purchase(plan, receiving=True)
            received = session.scalar(select_current(func.sum(PurchaseReceipt.quantity))
                .where(PurchaseReceipt.purchase_order_id == purchase_id, PurchaseReceipt.revoked_at.is_(None))) or 0
            remaining = purchase.quantity - received
            if payload.quantity > remaining:
                raise DomainError('purchase_receipt_exceeded', f'本次到货不能超过剩余数量 {remaining}', path='quantity', status_code=409)
            row = PurchaseReceipt(**values)
            session.add(row)
            session.flush()
            context, _ = order_context(session, order)
            session.add(WarehouseLot(warehouse_order_id=order.id, purchase_receipt_id=row.id,
                **stock_metadata(session, order, context),
                source_department_code='purchase',
                product_id=order.product_id, material_key=material_stock_key(context, order.material_node_id), quantity=row.quantity))
            session.flush()
            return {'id': row.id}
    except IntegrityError as exc:
        raise DomainError('purchase_receipt_conflict', '采购到料或提交标识冲突，请刷新后重试', status_code=409) from exc


def purchase_work_orders(page, page_size, *, department_scope):
    require_purchase_scope(department_scope)
    data, total = list_work_orders(page, page_size, department_scope=department_scope, department_code='purchase')
    with SessionLocal() as session:
        purchases = list(session.scalars(select_current(PurchaseOrder).where(
            PurchaseOrder.work_order_id.in_({row['id'] for row in data})).order_by(PurchaseOrder.id))) if data else []
        received = dict(session.execute(select_current(PurchaseReceipt.purchase_order_id, func.sum(PurchaseReceipt.quantity))
            .where(PurchaseReceipt.purchase_order_id.in_({row.id for row in purchases}), PurchaseReceipt.revoked_at.is_(None))
            .group_by(PurchaseReceipt.purchase_order_id)).all()) if purchases else {}
        users = usernames_by_ids(session, {row.actor_user_id for row in purchases})
        by_order = {}
        for row in purchases:
            quantity = received.get(row.id, 0)
            by_order.setdefault(row.work_order_id, []).append({'id': row.id, 'quantity': str(row.quantity),
                'vendor': row.vendor, 'purchase_no': row.purchase_no,
                'note': row.note, 'actor_username': users[row.actor_user_id],
                'created_at': row.created_at.astimezone(BUSINESS_TIMEZONE).strftime('%Y-%m-%d %H:%M:%S'),
                'received_quantity': str(quantity), 'remaining_quantity': str(row.quantity - quantity)})
        for row in data:
            row['purchases'] = by_order.get(row['id'], [])
            row['can_issue'] = False
        return data, total


def purchase_materials(page, page_size, *, department_scope, search=''):
    require_purchase_scope(department_scope)
    targets = execution_scope(department_scope)
    if targets is not None and 'purchase' not in targets:
        return [], 0
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        balance = lot_balances()
        batches = select_current(balance).join(WarehouseLot, WarehouseLot.id == balance.c.lot_id).where(
            WarehouseLot.purchase_receipt_id.is_not(None), balance.c.available + balance.c.reserved_quantity > 0).subquery()
        holdings = select(batches.c.order_id, func.sum(batches.c.available + batches.c.reserved_quantity).label('quantity'),
            func.sum(batches.c.available).label('available')
            ).group_by(batches.c.order_id).subquery()
        order = DepartmentWorkOrder
        query = select(order, ProductionPlan, holdings.c.quantity, holdings.c.available).join(ProductionPlan,
            ProductionPlan.id == order.production_plan_id).join(holdings, holdings.c.order_id == order.id
            ).where(order_department_filter('purchase'), ProductionPlan.confirmed_at.is_not(None), ProductionPlan.status != 'draft')
        if search:
            query = query.where(order.id.in_(matching_material_orders(search=search)))
        total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
        rows = session.execute(query.order_by(order.id.desc()).offset((page - 1) * page_size).limit(page_size)).all()
        if not rows:
            return [], total
        orders = serialize_work_orders(session, [(order, plan) for order, plan, _, _ in rows],
            include_components=False, include_assignments=False)
        return [{'order': order, 'held_quantity': str(int(held)), 'available_quantity': str(int(available))}
            for order, (_, _, held, available) in zip(orders, rows, strict=True)], total
