"""Business-only production reports from one consistent, batched read snapshot."""

from datetime import date
from decimal import Decimal

from domain.time import business_now
from sqlalchemy import func, select, tuple_

from database import SessionLocal
from modules.customer_orders.order_api import (
    order_dates_projection,
    order_source_records,
)
from modules.engineering.model_api import Product
from modules.errors import DomainError
from modules.organization.read_api import department_names
from modules.planning.completion import completed_quantities, plan_completion
from modules.planning.material_search import matching_material_orders
from modules.planning.persistence import (
    DepartmentWorkOrder,
    ProductionPlan,
    ProductionPlanItem,
)
from modules.planning.plan_design import (
    item_key,
    order_department_filter,
    plan_items,
    plan_material_context,
)
from modules.planning.report_workbook import ReportColumn, ReportSheet, build_workbook
from modules.planning.work_orders import serialize_work_orders
from modules.sales.customer_api import customer_names_by_ids

SOURCE_DATES = order_dates_projection()

STATUS_LABELS = {'draft': '草稿', 'confirmed': '已确认', 'cancelled': '已取消', 'completed': '已完成'}
SUMMARY_COLUMNS = tuple(ReportColumn(*values) for values in (
    ('产品', 28), ('计划号', 24), ('计划类型', 16), ('客户', 22), ('版本', 14), ('下单日期', 14), ('订单交期', 14),
    ('订单数', 14), ('计划数', 14), ('完成数', 14), ('生产目标达成率', 18, 'percent'), ('计划状态', 14),
))
DETAIL_COLUMNS = tuple(ReportColumn(*values) for values in (
    ('产品', 28), ('配件', 30), ('计划号', 24), ('订单交期', 14), ('版本', 14), ('部门', 16),
    ('订单数', 14), ('计划数', 14), ('交料日期', 14),
    ('累积到料', 24), ('累计出料', 14), ('合格', 14), ('报废', 14), ('返修', 14), ('遗失', 14),
    ('进度依据', 14), ('进度数量', 14), ('目标达成率', 16, 'percent'), ('计划状态', 14),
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


def report_plan_query(plan_no, delivery_from, delivery_to, department_code, *, plan_nos=()):
    statement = select(ProductionPlan).outerjoin(SOURCE_DATES, SOURCE_DATES.c.id == ProductionPlan.customer_order_id).where(ProductionPlan.status != 'draft', ProductionPlan.confirmed_at.is_not(None))
    if plan_nos:
        statement = statement.where(ProductionPlan.plan_no.in_(plan_nos))
    if plan_no:
        keyword = plan_no.strip().replace('!', '!!').replace('%', '!%').replace('_', '!_')
        statement = statement.where(ProductionPlan.plan_no.ilike(f'%{keyword}%', escape='!'))
    if delivery_from:
        statement = statement.where(SOURCE_DATES.c.delivery_date >= delivery_from)
    if delivery_to:
        statement = statement.where(SOURCE_DATES.c.delivery_date <= delivery_to)
    if department_code:
        statement = statement.where(select(DepartmentWorkOrder.id).where(
            DepartmentWorkOrder.production_plan_id == ProductionPlan.id, order_department_filter(department_code)).exists())
    return statement.order_by(func.coalesce(SOURCE_DATES.c.delivery_date, date.max), ProductionPlan.id)


def report_batches(session, statement, department_code, product="", *, include_orders=True):
    after = None
    while True:
        query = statement
        if after is not None:
            query = query.where(tuple_(func.coalesce(SOURCE_DATES.c.delivery_date, date.max), ProductionPlan.id) > after)
        plans = list(session.scalars(query.limit(100)))
        if not plans:
            return
        sources = order_source_records(session, {plan.customer_order_id for plan in plans if plan.customer_order_id is not None})
        ids = {plan.id for plan in plans}
        items = list(session.scalars(select(ProductionPlanItem).where(
            ProductionPlanItem.production_plan_id.in_(ids)).order_by(ProductionPlanItem.production_plan_id, ProductionPlanItem.product_id)))
        if ids - {item.production_plan_id for item in items}:
            raise DomainError('report_plan_missing_items', '计划缺少产品明细，无法导出完整报表', status_code=409)
        after = (sources.get(plans[-1].customer_order_id, {}).get('delivery_date') or date.max, plans[-1].id)
        if not include_orders:
            yield plans, items, [], sources
            continue
        orders_query = select(DepartmentWorkOrder, ProductionPlan).join(
            ProductionPlan, ProductionPlan.id == DepartmentWorkOrder.production_plan_id).where(ProductionPlan.id.in_(ids))
        if department_code:
            orders_query = orders_query.where(order_department_filter(department_code))
        rows = session.execute(orders_query).all()
        ordered_items = plan_items(session, {item_key(order) for order, _ in rows}, with_design=True)
        contexts = {key: plan_material_context(item) for key, item in ordered_items.items()}
        orders = serialize_work_orders(session, rows, include_components=False, include_assignments=False,
            items=ordered_items, contexts=contexts)
        ranks = {key: context['ranks'] for key, context in contexts.items()}
        by_id = {plan.id: plan for plan in plans}
        orders.sort(key=lambda order: (sources.get(by_id[order['production_plan_id']].customer_order_id, {}).get('delivery_date') or date.max,
            order['production_plan_id'], order['product_id'],
            ranks[(order['production_plan_id'], order['product_id'])][order['department_node_id']],
            order['part_no'], order['id']))
        if product.strip():
            term = product.strip().casefold()
            orders = [order for order in orders if term in (
                order['factory_code'] + ' ' + order['product_name'] + ' ' + order['part_no'] + ' ' + order['part_name']).casefold()]
            matched = {(order['production_plan_id'], order['product_id']) for order in orders}
            items = [item for item in items if (item.production_plan_id, item.product_id) in matched
                     or term in (item.factory_code + ' ' + item.product_name).casefold()]
        yield plans, items, orders, sources


def attainment(quantity, target):
    return (Decimal(quantity) / Decimal(target)).quantize(Decimal('0.0001')) if target else None


def quantity_value(value):
    return int(value) if value.isdecimal() else value


def summary_rows(session, statement, product=""):
    filtered = bool(product.strip())
    for plans, items, orders, sources in report_batches(session, statement, None, product, include_orders=filtered):
        completed = completed_quantities(session, orders) if filtered else plan_completion(session, {plan.id for plan in plans})[0]
        customers = customer_names_by_ids(session, {plan.customer_id for plan in plans})
        by_plan = {plan.id: plan for plan in plans}
        items.sort(key=lambda item: (sources.get(by_plan[item.production_plan_id].customer_order_id, {}).get('delivery_date') or date.max, item.production_plan_id, item.product_id))
        for item in items:
            plan = by_plan[item.production_plan_id]
            done = completed.get((plan.id, item.product_id), 0)
            plan_type = '配件备料' if item.preparation_parts else '成品备料' if plan.kind == 'stock' else '订单生产'
            yield (f'{item.factory_code} · {item.product_name}', plan.plan_no, plan_type, customers.get(plan.customer_id, '跨客户备料'), item.version_value,
                sources.get(plan.customer_order_id, {}).get('order_date'), sources.get(plan.customer_order_id, {}).get('delivery_date'), sources[plan.customer_order_id]['quantities'][item.product_id] if plan.kind == 'order' else None, item.plan_quantity, done, attainment(done, item.plan_quantity), STATUS_LABELS[plan.status])


def detail_rows(session, statement, department_code, product=""):
    for plans, items, orders, sources in report_batches(session, statement, department_code, product):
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
            yield (f"{order['factory_code']} · {order['product_name']}", order['part_name'], plan.plan_no, sources.get(plan.customer_order_id, {}).get('delivery_date'),
                by_item[(order['production_plan_id'], order['product_id'])].version_value,
                order['department_name'], order['order_quantity'] if plan.kind == 'order' else None, order['plan_quantity'],
                date.fromisoformat(order['scheduled_date']) if order['scheduled_date'] else None, quantity_value(order['received_quantity']), int(order['issued_quantity']),
                int(order['good_quantity']) if order['requires_inspection'] else None,
                int(order['scrap_quantity']) if order['requires_inspection'] else None,
                int(order['rework_quantity']) if order['requires_inspection'] else None,
                int(order['lost_quantity']) if order['requires_inspection'] else None,
                basis, int(quantity), attainment(quantity, order['plan_quantity']), STATUS_LABELS[plan.status])


def export_production_report(*, report_type, department_code, plan_nos, delivery_from, delivery_to, department_scope, product=""):
    validate_report_filters(report_type, department_code, delivery_from, delivery_to, department_scope)
    selected = tuple(dict.fromkeys(value.strip() for value in plan_nos))
    if any(not value or len(value) > 200 for value in selected):
        raise DomainError('report_order_numbers_invalid', '请选择有效计划号', path='plan_nos')
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        names = department_names(session)
        if department_code and department_code not in names:
            raise DomainError('report_department_missing', '所选部门不存在', status_code=404)
        statement = report_plan_query(None, delivery_from, delivery_to, department_code, plan_nos=selected)
        if product.strip():
            term = product.strip()
            matching_plans = select(ProductionPlanItem.production_plan_id).join(Product, Product.id == ProductionPlanItem.product_id).where(
                Product.factory_code.icontains(term, autoescape=True) | Product.product_name.icontains(term, autoescape=True),
            ).union(select(DepartmentWorkOrder.production_plan_id).where(DepartmentWorkOrder.id.in_(matching_material_orders(term))))
            statement = statement.where(ProductionPlan.id.in_(matching_plans))
        if session.scalar(statement.limit(1)) is None:
            raise DomainError('report_empty', '筛选范围内暂无可导出数据', status_code=404)
        selection_label = '、'.join(selected[:3]) + (f' 等{len(selected)}个计划' if len(selected) > 3 else '') if selected else '全部'
        subtitle = f'产品/物料：{product or "全部"}   订单交期：{delivery_from or "不限"} 至 {delivery_to or "不限"}   计划号：{selection_label}   导出时间：{business_now():%Y-%m-%d %H:%M}'
        if report_type == 'summary':
            sheets = (ReportSheet('计划总览', SUMMARY_COLUMNS, summary_rows(session, statement, product)),
                ReportSheet('部门进度', DETAIL_COLUMNS, detail_rows(session, statement, None, product)))
            filename = '生产进度总表.xlsx'
        else:
            sheets = (ReportSheet('部门表', DETAIL_COLUMNS, detail_rows(session, statement, department_code, product)),)
            subtitle = f'部门：{names[department_code]}   {subtitle}'
            filename = f'{names[department_code]}部门表.xlsx'
        return build_workbook(sheets, subtitle), filename


def report_plan_choices(*, report_type, department_code, plan_no, delivery_from, delivery_to, department_scope):
    validate_report_filters(report_type, department_code, delivery_from, delivery_to, department_scope)
    with SessionLocal() as session:
        if department_code and department_code not in department_names(session, {department_code}):
            raise DomainError('report_department_missing', '所选部门不存在', status_code=404)
        statement = report_plan_query(plan_no, delivery_from, delivery_to, department_code)
        return [{'value': value} for value in session.scalars(statement.with_only_columns(ProductionPlan.plan_no).limit(20))]
