"""Plan-scoped stock visibility without production-side warehouse authority."""

from database import SessionLocal
from sqlalchemy import select, tuple_

from modules.errors import DomainError
from modules.planning.current_records import select_current
from modules.planning.material_search import filter_dates
from modules.planning.persistence import (
    DepartmentWorkOrder,
    ProductionPlan,
    ProductionPlanItem,
    WarehouseLot,
)
from modules.planning.snapshots import order_department_filter
from modules.planning.warehouse_dispatch_queries import route_targets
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


def plan_stocks(plan_id, page, page_size, *, department_scope, keyword='', date_from=None, date_to=None):
    require_production_scope(department_scope)
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        orders = list(session.scalars(select(DepartmentWorkOrder).join(ProductionPlan,
            ProductionPlan.id == DepartmentWorkOrder.production_plan_id).where(
            DepartmentWorkOrder.production_plan_id == plan_id, ProductionPlan.status == 'confirmed',
            order_department_filter(department_scope))))
        if not orders:
            raise DomainError('material_request_plan_scope', '该计划没有本部门已确认工单', status_code=403)
        items = list(session.scalars(select(ProductionPlanItem).where(ProductionPlanItem.production_plan_id == plan_id,
            ProductionPlanItem.product_id.in_({order.product_id for order in orders}))))
        balances = lot_balances()
        statement = select_current(balances).where(
            balances.c.available + balances.c.reserved_quantity > 0,
            balances.c.stock_location.in_(('transit', 'finished')),
            balances.c.lot_id.in_(select(WarehouseLot.id).where(
                tuple_(WarehouseLot.product_id, WarehouseLot.version).in_({(item.product_id, item.version) for item in items}))))
        statement = filter_dates(statement, balances.c.arrived_at, date_from, date_to, timestamp=True)
        statement = filter_stock_keyword(session, statement, balances, keyword)
        data, total = stock_page(session, statement, balances, page, page_size)
        own_ids = {order.id for order in orders}
        for row in data:
            lot = session.get(WarehouseLot, row['id'])
            row['targets'] = [target for target in route_targets(session, lot, plan_id)
                              if target['target_order_id'] in own_ids] if lot.stock_location == 'transit' else []
        return data, total
