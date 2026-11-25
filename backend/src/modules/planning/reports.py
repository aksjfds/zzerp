"""Business-only production reports from one consistent, batched read snapshot."""

from datetime import date
from decimal import Decimal

from database import SessionLocal
from domain.time import business_now
from sqlalchemy import select, tuple_

from modules.errors import DomainError
from modules.organization.read_api import department_names
from modules.planning.completion import completed_quantities
from modules.planning.persistence import (
    DepartmentWorkOrder,
    ProductionPlan,
    ProductionPlanItem,
)
from modules.planning.report_workbook import ReportColumn, ReportSheet, build_workbook
from modules.planning.snapshots import (
    item_key,
    order_department_filter,
    snapshot_department_orders,
)
from modules.planning.work_orders import serialize_work_orders
from modules.sales.customer_api import customer_names_by_ids

STATUS_LABELS = {'draft': '草稿', 'confirmed': '已确认', 'cancelled': '已取消', 'completed': '已完成'}
SUMMARY_COLUMNS = tuple(ReportColumn(*values) for values in (
    ('产品', 28), ('订单号', 24), ('客户', 22), ('外观版本', 14), ('下单日期', 14), ('订单交期', 14),
    ('订单数量', 14), ('库存抵扣', 14), ('生产数量', 14), ('成品入仓', 14), ('生产目标达成率', 18, 'percent'), ('订单状态', 14),
))
DETAIL_COLUMNS = tuple(ReportColumn(*values) for values in (
    ('产品', 28), ('配件/装配体', 30), ('订单号', 24), ('订单交期', 14), ('外观版本', 14), ('部门', 16),
    ('订单数量', 14), ('任务数量', 14), ('交料日期', 14),
    ('累积到料', 24), ('累计出料', 14), ('合格', 14), ('报废', 14), ('返修', 14), ('遗失', 14),
    ('进度依据', 14), ('进度数量', 14), ('目标达成率', 16, 'percent'), ('订单状态', 14),
))


def validate_report_filters(report_type, department_code, delivery_from, delivery_to, department_scope):
    if department_scope is not None:
        raise DomainError('report_access_denied', '生产报表仅业务账号可导出', status_code=403)
    if report_type not in {'summary', 'department'}:
        raise DomainError('report_type_invalid', '请选择总表或部门表', path='report_type')
    if (report_type == 'department') != bool(department_code):
        raise DomainError('report_department_required', '部门表须选择部门，总表不指定部门', path='department_code')
    if delivery_from and delivery_to and delivery_from > delivery_to:
        raise DomainError('report_date_range', '订单交期开始日期不能晚于结束日期', path='delivery_from')


def report_plan_query(order_no, delivery_from, delivery_to, department_code, *, order_nos=()):
    statement = select(ProductionPlan).where(ProductionPlan.status != 'draft', ProductionPlan.confirmed_at.is_not(None))
    if order_nos:
        statement = statement.where(ProductionPlan.order_no.in_(order_nos))
    if order_no:
        keyword = order_no.strip().replace('!', '!!').replace('%', '!%').replace('_', '!_')
        statement = statement.where(ProductionPlan.order_no.ilike(f'%{keyword}%', escape='!'))
    if delivery_from:
        statement = statement.where(ProductionPlan.delivery_date >= delivery_from)
    if delivery_to:
        statement = statement.where(ProductionPlan.delivery_date <= delivery_to)
    if department_code:
        statement = statement.where(select(DepartmentWorkOrder.id).where(
            DepartmentWorkOrder.production_plan_id == ProductionPlan.id, order_department_filter(department_code)).exists())
    return statement.order_by(ProductionPlan.delivery_date, ProductionPlan.id)


def report_batches(session, statement, department_code):
    after = None
    while True:
        query = statement
        if after is not None:
            query = query.where(tuple_(ProductionPlan.delivery_date, ProductionPlan.id) > after)
        plans = list(session.scalars(query.limit(100)))
        if not plans:
            return
        ids = {plan.id for plan in plans}
        items = list(session.scalars(select(ProductionPlanItem).where(
            ProductionPlanItem.production_plan_id.in_(ids)).order_by(ProductionPlanItem.production_plan_id, ProductionPlanItem.product_id)))
        if ids - {item.production_plan_id for item in items}:
            raise DomainError('report_plan_missing_items', '订单缺少产品明细，无法导出完整报表', status_code=409)
        orders_query = select(DepartmentWorkOrder, ProductionPlan).join(
            ProductionPlan, ProductionPlan.id == DepartmentWorkOrder.production_plan_id).where(ProductionPlan.id.in_(ids))
        if department_code:
            orders_query = orders_query.where(order_department_filter(department_code))
        rows = session.execute(orders_query).all()
        orders = serialize_work_orders(session, rows, include_components=False, include_assignments=False)
        ranks = snapshot_department_orders(session, {item_key(order) for order, _ in rows})
        by_id = {plan.id: plan for plan in plans}
        orders.sort(key=lambda order: (by_id[order['production_plan_id']].delivery_date,
            order['production_plan_id'], order['product_id'],
            ranks[(order['production_plan_id'], order['product_id'])][order['department_node_id']],
            order['part_no'], order['id']))
        yield plans, items, orders
        after = (plans[-1].delivery_date, plans[-1].id)


def attainment(quantity, target):
    return (Decimal(quantity) / Decimal(target)).quantize(Decimal('0.0001')) if target else None


def quantity_value(value):
    return int(value) if value.isdecimal() else value


def summary_rows(session, statement):
    for plans, items, orders in report_batches(session, statement, None):
        completed = completed_quantities(session, orders)
        customers = customer_names_by_ids(session, {plan.customer_id for plan in plans})
        by_plan = {plan.id: plan for plan in plans}
        items.sort(key=lambda item: (by_plan[item.production_plan_id].delivery_date, item.production_plan_id, item.product_id))
        for item in items:
            plan = by_plan[item.production_plan_id]
            done = completed.get((plan.id, item.product_id), 0)
            yield (f'{item.factory_code} · {item.product_name}', plan.order_no, customers[plan.customer_id], item.source_version_value,
                plan.order_date, plan.delivery_date, item.order_quantity, item.finished_stock_quantity,
                item.production_quantity, done, attainment(done, item.production_quantity), STATUS_LABELS[plan.status])


def detail_rows(session, statement, department_code):
    for plans, items, orders in report_batches(session, statement, department_code):
        by_item = {(item.production_plan_id, item.product_id): item for item in items}
        by_plan = {plan.id: plan for plan in plans}
        for order in orders:
            plan = by_plan[order['production_plan_id']]
            if order['requires_inspection']:
                quantity, basis = order['good_quantity'], '合格'
            elif order['department_code'] in {'warehouse', 'finished'}:
                quantity = order['received_quantity']
                basis = '入仓' if order['department_code'] == 'finished' else '入库'
            else:
                quantity, basis = order['issued_quantity'], '出料'
            yield (f"{order['factory_code']} · {order['product_name']}", order['part_name'], plan.order_no, plan.delivery_date,
                by_item[(order['production_plan_id'], order['product_id'])].source_version_value,
                order['department_name'], order['order_quantity'], order['task_quantity'],
                date.fromisoformat(order['scheduled_date']) if order['scheduled_date'] else None, quantity_value(order['received_quantity']), int(order['issued_quantity']),
                int(order['good_quantity']) if order['requires_inspection'] else None,
                int(order['scrap_quantity']) if order['requires_inspection'] else None,
                int(order['rework_quantity']) if order['requires_inspection'] else None,
                int(order['lost_quantity']) if order['requires_inspection'] else None,
                basis, int(quantity), attainment(quantity, order['task_quantity']), STATUS_LABELS[plan.status])


def export_production_report(*, report_type, department_code, order_nos, delivery_from, delivery_to, department_scope):
    validate_report_filters(report_type, department_code, delivery_from, delivery_to, department_scope)
    selected = tuple(dict.fromkeys(value.strip() for value in order_nos))
    if any(not value or len(value) > 200 for value in selected):
        raise DomainError('report_order_numbers_invalid', '请选择有效订单号', path='order_nos')
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        names = department_names(session)
        if department_code and department_code not in names:
            raise DomainError('report_department_missing', '所选部门不存在', status_code=404)
        statement = report_plan_query(None, delivery_from, delivery_to, department_code, order_nos=selected)
        if session.scalar(statement.limit(1)) is None:
            raise DomainError('report_empty', '筛选范围内暂无可导出数据', status_code=404)
        selection_label = '、'.join(selected[:3]) + (f' 等{len(selected)}个订单' if len(selected) > 3 else '') if selected else '全部'
        subtitle = f'订单交期：{delivery_from or "不限"} 至 {delivery_to or "不限"}   订单号：{selection_label}   导出时间：{business_now():%Y-%m-%d %H:%M}'
        if report_type == 'summary':
            sheets = (ReportSheet('订单总览', SUMMARY_COLUMNS, summary_rows(session, statement)),
                ReportSheet('部门进度', DETAIL_COLUMNS, detail_rows(session, statement, None)))
            filename = '生产进度总表.xlsx'
        else:
            sheets = (ReportSheet('部门表', DETAIL_COLUMNS, detail_rows(session, statement, department_code)),)
            subtitle = f'部门：{names[department_code]}   {subtitle}'
            filename = f'{names[department_code]}部门表.xlsx'
        return build_workbook(sheets, subtitle), filename


def report_order_choices(*, report_type, department_code, order_no, delivery_from, delivery_to, department_scope):
    validate_report_filters(report_type, department_code, delivery_from, delivery_to, department_scope)
    with SessionLocal() as session:
        if department_code and department_code not in department_names(session, {department_code}):
            raise DomainError('report_department_missing', '所选部门不存在', status_code=404)
        statement = report_plan_query(order_no, delivery_from, delivery_to, department_code)
        return [{'value': value} for value in session.scalars(statement.with_only_columns(ProductionPlan.order_no).limit(20))]
