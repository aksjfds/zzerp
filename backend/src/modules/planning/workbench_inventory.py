"""Plan-scoped stock visibility without production-side warehouse authority."""

from hashlib import sha256
from json import dumps

from query_filters import search_term, time_ordering
from sqlalchemy import select

from database import SessionLocal
from modules.errors import DomainError
from modules.planning.current_records import select_current
from modules.planning.material_search import filter_dates
from modules.planning.persistence import (
    DepartmentWorkOrder,
    ProductionPlan,
    WarehouseLot,
)
from modules.planning.plan_design import order_department_filter
from modules.planning.warehouse_dispatch_queries import StockRouteMatcher
from modules.planning.warehouse_queries import (
    filter_stock_keyword,
    serialize_stock_rows,
)
from modules.planning.warehouse_stock import lot_balances


def require_production_scope(scope):
    if scope is None or scope in {'warehouse', 'purchase', 'finished'}:
        raise DomainError('material_request_scope', '请使用本人生产部门账号', status_code=403)


def stock_plan_choices(*, department_scope):
    require_production_scope(department_scope)
    with SessionLocal() as session:
        plans = session.scalars(select(ProductionPlan).join(DepartmentWorkOrder,
            DepartmentWorkOrder.production_plan_id == ProductionPlan.id).where(
            ProductionPlan.status == 'confirmed', order_department_filter(department_scope)).distinct().order_by(ProductionPlan.id.desc()))
        return [{'id': plan.id, 'plan_no': plan.plan_no} for plan in plans]


def plan_stocks(plan_id, page, page_size, *, department_scope, keyword='', date_from=None, date_to=None, table_filters=None):
    require_production_scope(department_scope)
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        orders = list(session.scalars(select(DepartmentWorkOrder).join(ProductionPlan,
            ProductionPlan.id == DepartmentWorkOrder.production_plan_id).where(
            DepartmentWorkOrder.production_plan_id == plan_id, ProductionPlan.status == 'confirmed',
            order_department_filter(department_scope))))
        if not orders:
            raise DomainError('material_request_plan_scope', '该计划没有本部门已确认工单', status_code=403)
        candidate_lots = select(WarehouseLot.id).where(WarehouseLot.stock_location == 'transit',
            WarehouseLot.product_id.in_({order.product_id for order in orders}))
        balances = lot_balances(lot_ids=candidate_lots)
        statement = select_current(balances).where(balances.c.available + balances.c.reserved_quantity > 0)
        statement = filter_dates(statement, balances.c.arrived_at, date_from, date_to, timestamp=True)
        statement = filter_stock_keyword(session, statement, balances, search_term(table_filters) or keyword)
        statement = statement.order_by(*time_ordering(table_filters, {'arrival_date': balances.c.arrived_at},
            (balances.c.arrived_at.desc(), balances.c.lot_id.desc())))
        groups = {}
        for stock, _, choices in eligible_stocks(session, statement, plan_id, {order.id for order in orders}):
            identity = stock_group(stock)
            row = groups.setdefault(identity['key'], identity | {'available_quantity': 0, 'reserved_quantity': 0, 'targets': {}})
            available = int(stock['available_quantity'])
            row['available_quantity'] += available
            row['reserved_quantity'] += int(stock['reserved_quantity'])
            for target in choices:
                pair = (target['warehouse_order_id'], target['target_order_id'])
                entry = row['targets'].setdefault(pair, target | {'available_quantity': 0})
                entry['available_quantity'] += available
        result = []
        for row in groups.values():
            targets = [target | {'available_quantity': str(target['available_quantity'] // target['source_units_per_item'])}
                for target in row['targets'].values()]
            result.append(row | {'targets': targets, 'available_quantity': str(row['available_quantity']),
                'reserved_quantity': str(row['reserved_quantity'])})
        if page_size is None:
            return result, len(result)
        start = (page - 1) * page_size
        return result[start:start + page_size], len(result)


def stock_group(stock):
    attributes = {key: stock[key] for key in ('stock_location', 'product', 'material', 'version_value')}
    attributes.update(source_department=stock['source_department'] or None,
        processing_status=stock['processing_status'] or None)
    signature = dumps(attributes, sort_keys=True, ensure_ascii=False)
    return attributes | {'key': sha256(signature.encode()).hexdigest()}


def eligible_stocks(session, statement, plan_id, target_ids, *, locked_lots=None):
    rows = session.execute(statement).all()
    if not rows:
        return
    lots = locked_lots
    if lots is None:
        lots = {lot.id: lot for lot in session.scalars(select_current(WarehouseLot).where(
            WarehouseLot.id.in_({row.lot_id for row in rows})))}
    matcher = StockRouteMatcher(session, plan_id)
    matcher.prime_sources(lots.values())
    matching_rows, target_choices = [], {}
    for row in rows:
        lot = lots[row.lot_id]
        choices = [target for target in matcher.targets(lot, available=int(row.available))
            if target['target_order_id'] in target_ids]
        if choices:
            matching_rows.append(row)
            target_choices[row.lot_id] = choices
    for stock in serialize_stock_rows(session, matching_rows, lots=lots):
        yield stock, lots[stock['id']], target_choices[stock['id']]


def request_stock_group(session, order, group_key, warehouse_order_id, quantity, *, lock=False):
    candidates = select_current(WarehouseLot).where(
        WarehouseLot.product_id == order.product_id, WarehouseLot.stock_location == 'transit')
    lots = None
    if lock:
        lots = {lot.id: lot for lot in session.scalars(candidates.order_by(WarehouseLot.id).with_for_update())}
    balances = lot_balances(lot_ids=lots if lots is not None else candidates.with_only_columns(WarehouseLot.id))
    statement = select_current(balances).where(balances.c.available > 0).order_by(balances.c.lot_id)
    eligible, group, factor = [], None, 1
    for stock, lot, choices in eligible_stocks(session, statement, order.production_plan_id, {order.id}, locked_lots=lots):
        identity = stock_group(stock)
        if identity['key'] != group_key:
            continue
        target = next((target for target in choices if target['warehouse_order_id'] == warehouse_order_id), None)
        if target is not None:
            eligible.append((lot, int(stock['available_quantity'])))
            group, factor = identity, target['source_units_per_item']
    available = sum(amount for _, amount in eligible)
    if not available:
        raise DomainError('warehouse_stock_insufficient', '所选库存组无可用数量或已不匹配收料工单，请刷新后重试', status_code=409)
    if quantity > available:
        raise DomainError('material_request_quantity', f'仓库可用 {available}，申请数量 {quantity}，请刷新后重试', status_code=409)
    if quantity % factor:
        raise DomainError('material_request_units', '领料数量须为每件用量的整数倍', path='quantity')
    return group, eligible
