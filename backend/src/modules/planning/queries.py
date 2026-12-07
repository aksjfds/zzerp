from datetime import date

from database import SessionLocal
from domain.production_operations import flow_operation_name
from query_filters import search_term, time_ordering
from schemas.engineering import ProcessFlowPayload
from sqlalchemy import case, func, select

from modules.customer_orders.order_api import order_dates_projection
from modules.engineering.model_api import Product, ProductBom, ProductVersion
from modules.errors import DomainError
from modules.planning.persistence import (
    PlanProductRoute,
    ProductionPlan,
    ProductionPlanItem,
)
from modules.planning.plan_design import execution_design, plan_items
from modules.planning.serializers import serialize_plans


def load_plan(session, plan_id: int, *, for_update: bool = False) -> ProductionPlan:
    statement = select(ProductionPlan).where(ProductionPlan.id == plan_id)
    if for_update:
        statement = statement.with_for_update()
    plan = session.scalar(statement)
    if plan is None:
        raise DomainError("production_plan_not_found", "生产计划不存在", status_code=404)
    return plan


def literal_contains(value):
    return '%' + value.strip().replace('!', '!!').replace('%', '!%').replace('_', '!_') + '%'


SOURCE_DATES = order_dates_projection()


def plan_ordering(sort_by, sort_direction):
    plan = ProductionPlan
    supported = {
        'status': case({'draft': 0, 'confirmed': 1, 'completed': 2, 'cancelled': 3}, value=plan.status, else_=4),
        'order_date': SOURCE_DATES.c.order_date,
        'delivery_date': SOURCE_DATES.c.delivery_date,
    }
    column = supported.get(sort_by)
    stable = (plan.updated_at.desc(), plan.id.desc())
    if column is None:
        return stable
    return (column.asc() if sort_direction == 'asc' else column.desc(), *stable)


def list_order_plan_links(customer_order_ids: list[int]) -> list[dict]:
    if not customer_order_ids or len(customer_order_ids) > 200 or any(value < 1 for value in customer_order_ids):
        raise DomainError('plan_order_ids_invalid', '请选择有效的客户订单')
    with SessionLocal() as session:
        rows = session.execute(select(ProductionPlan.customer_order_id, ProductionPlanItem.customer_order_item_id, ProductionPlanItem.plan_item_id,
            ProductionPlan.id, ProductionPlan.plan_no, ProductVersion.value)
            .join(ProductionPlanItem, ProductionPlanItem.production_plan_id == ProductionPlan.id)
            .join(ProductVersion, (ProductVersion.product_id == ProductionPlanItem.product_id) & (ProductVersion.version == ProductionPlanItem.version))
            .where(ProductionPlan.kind == 'order', ProductionPlan.customer_order_id.in_(set(customer_order_ids)))
            .order_by(ProductionPlan.id.desc(), ProductionPlanItem.plan_item_id))
        return [{'customer_order_id': order_id, 'customer_order_item_id': order_item_id, 'plan_item_id': plan_item_id, 'plan_id': plan_id, 'plan_no': number, 'version_value': version}
                for order_id, order_item_id, plan_item_id, plan_id, number, version in rows]


def plan_product_filter(term):
    pattern = literal_contains(term)
    item, route = ProductionPlanItem, PlanProductRoute
    return select(item.product_id).join(Product, Product.id == item.product_id).where(item.production_plan_id == ProductionPlan.id,
        Product.factory_code.ilike(pattern, escape='!') | Product.product_name.ilike(pattern, escape='!')
        | select(ProductBom.id).where(ProductBom.product_id == item.product_id, ProductBom.product_version == item.version,
            ProductBom.part_no.ilike(pattern, escape='!') | ProductBom.part_name.ilike(pattern, escape='!')).correlate(item).exists()
        | select(route.product_id).where(route.production_plan_id == item.production_plan_id,
            route.plan_item_id == item.plan_item_id,
            route.part_no.ilike(pattern, escape='!') | route.part_name.ilike(pattern, escape='!')).correlate(item).exists()).exists()


def list_plans(
    page: int, page_size: int, *, plan_no: str | None = None, product_keyword: str | None = None,
    order_from: date | None = None, order_to: date | None = None,
    delivery_from: date | None = None, delivery_to: date | None = None,
    sort_by: str | None = None, sort_direction: str = 'asc', kind=None, plan_id: int | None = None, is_completed: bool | None = None,
    table_filters=None,
) -> tuple[list[dict], int]:
    conditions = []
    if is_completed is not None:
        conditions.append(ProductionPlan.status == 'completed' if is_completed else ProductionPlan.status != 'completed')
    if plan_id is not None:
        conditions.append(ProductionPlan.id == plan_id)
    if kind is not None:
        if kind not in {'order', 'stock'}:
            raise DomainError('plan_kind_invalid', '无效计划类型')
        conditions.append(ProductionPlan.kind == kind)
    if plan_no and plan_no.strip():
        conditions.append(ProductionPlan.plan_no.ilike(literal_contains(plan_no), escape='!'))
    if product_keyword and product_keyword.strip():
        conditions.append(plan_product_filter(product_keyword))
    for first, last, column, label, path in (
        (order_from, order_to, SOURCE_DATES.c.order_date, '下单日期', 'order_from'),
        (delivery_from, delivery_to, SOURCE_DATES.c.delivery_date, '交货日期', 'delivery_from'),
    ):
        if first and last and first > last:
            raise DomainError('plan_date_range_invalid', f'{label}开始日期不能晚于结束日期', path=path)
        if first:
            conditions.append(column >= first)
        if last:
            conditions.append(column <= last)
    term = search_term(table_filters)
    if term:
        conditions.append(ProductionPlan.plan_no.icontains(term, autoescape=True) | plan_product_filter(term))
    statement = select(ProductionPlan).outerjoin(SOURCE_DATES, SOURCE_DATES.c.id == ProductionPlan.customer_order_id).where(*conditions)
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        plans = list(session.scalars(
            statement
            .order_by(*time_ordering(table_filters, {'order_date': SOURCE_DATES.c.order_date, 'delivery_date': SOURCE_DATES.c.delivery_date, 'created_at': ProductionPlan.created_at}, plan_ordering(sort_by, sort_direction)))
            .offset((page - 1) * page_size)
            .limit(page_size)
        ))
        total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
        return serialize_plans(session, plans), total


def get_plan(plan_id: int) -> dict:
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        return serialize_plans(session, [load_plan(session, plan_id)])[0]


def get_plan_product_design(plan_id: int, plan_item_id: int, *, department_scope: str | None) -> dict:
    if department_scope is not None:
        raise DomainError("plan_design_access_denied", "生产账号仅可查看所属部门工单", status_code=403)
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        key = (plan_id, plan_item_id)
        item = plan_items(session, {key}, with_design=True).get(key)
        if item is None:
            raise DomainError("plan_product_not_found", "计划产品不存在", status_code=404)
        stored_flow, bom = execution_design(item)
        drawing = ProcessFlowPayload.model_validate(stored_flow)
        used_bom_ids = {node.bom_item_id for node in drawing.nodes if node.type == 'part'}
        for node in drawing.nodes:
            if node.type == 'department':
                node.label = flow_operation_name(node)
        flow = drawing.model_dump(exclude_none=True, exclude={'assembly_bom_labels'})
        return {
            "product_id": item.product_id, "version": item.version,
            "version_value": item.version_value,
            "product_name": item.product_name, "factory_code": item.factory_code,
            "customer_code": item.customer_code, "bom_items": [part for part in bom if part['id'] in used_bom_ids] if item.preparation_parts else bom,
            "process_flow": flow,
        }
