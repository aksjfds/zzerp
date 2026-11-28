"""Plan-scoped stock visibility without production-side warehouse authority."""

from database import SessionLocal
from query_filters import search_term
from sqlalchemy import select

from modules.errors import DomainError
from modules.planning.current_records import select_current
from modules.planning.material_search import filter_dates
from modules.planning.persistence import (
    DepartmentWorkOrder,
    ProductionPlan,
    WarehouseLot,
)
from modules.planning.snapshots import order_department_filter
from modules.planning.warehouse_dispatch_queries import StockRouteMatcher
from modules.planning.warehouse_queries import filter_stock_keyword, stock_page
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
        balances = lot_balances()
        statement = select_current(balances).where(
            balances.c.available + balances.c.reserved_quantity > 0,
            balances.c.stock_location == 'transit',
            balances.c.lot_id.in_(select(WarehouseLot.id).where(
                WarehouseLot.product_id.in_({order.product_id for order in orders}))))
        statement = filter_dates(statement, balances.c.arrived_at, date_from, date_to, timestamp=True)
        statement = filter_stock_keyword(session, statement, balances, search_term(table_filters) or keyword)
        own_ids = {order.id for order in orders}
        candidates = session.execute(statement).all()
        lots = {lot.id: lot for lot in session.scalars(select_current(WarehouseLot).where(
            WarehouseLot.id.in_({row.lot_id for row in candidates})))}
        matcher = StockRouteMatcher(session, plan_id)
        matcher.prime_sources(lots.values())
        eligible = {}
        for row in candidates:
            choices = [target for target in matcher.targets(lots[row.lot_id], available=int(row.available))
                       if target['target_order_id'] in own_ids]
            if choices:
                eligible[row.lot_id] = choices
        if not eligible:
            return [], 0
        statement = statement.where(balances.c.lot_id.in_(eligible))
        data, total = stock_page(session, statement, balances, page, page_size, table_filters=table_filters)
        for row in data:
            row['targets'] = eligible[row['id']]
        return data, total
