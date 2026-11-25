from datetime import date

from database import SessionLocal
from domain.route_order import department_route_order
from schemas.engineering import ProcessFlowPayload
from sqlalchemy import case, func, select

from modules.errors import DomainError
from modules.organization.read_api import department_label
from modules.planning.persistence import ProductionPlan, ProductionPlanItem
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


def plan_ordering(sort_by, sort_direction):
    plan = ProductionPlan
    supported = {
        'status': case({'draft': 0, 'confirmed': 1, 'completed': 2, 'cancelled': 3}, value=plan.status, else_=4),
        'order_date': plan.order_date,
        'delivery_date': plan.delivery_date,
    }
    column = supported.get(sort_by)
    stable = (plan.updated_at.desc(), plan.id.desc())
    if column is None:
        return stable
    return (column.asc() if sort_direction == 'asc' else column.desc(), *stable)


def list_plans(
    page: int, page_size: int, *, order_no: str | None = None, product_keyword: str | None = None,
    order_from: date | None = None, order_to: date | None = None,
    delivery_from: date | None = None, delivery_to: date | None = None,
    sort_by: str | None = None, sort_direction: str = 'asc',
) -> tuple[list[dict], int]:
    conditions = []
    if order_no and order_no.strip():
        conditions.append(ProductionPlan.order_no.ilike(literal_contains(order_no), escape='!'))
    if product_keyword and product_keyword.strip():
        pattern = literal_contains(product_keyword)
        item = ProductionPlanItem
        conditions.append(select(item.product_id).where(
            item.production_plan_id == ProductionPlan.id,
            item.factory_code.ilike(pattern, escape='!') | item.product_name.ilike(pattern, escape='!'),
        ).exists())
    for first, last, column, label, path in (
        (order_from, order_to, ProductionPlan.order_date, '下单日期', 'order_from'),
        (delivery_from, delivery_to, ProductionPlan.delivery_date, '交货日期', 'delivery_from'),
    ):
        if first and last and first > last:
            raise DomainError('plan_date_range_invalid', f'{label}开始日期不能晚于结束日期', path=path)
        if first:
            conditions.append(column >= first)
        if last:
            conditions.append(column <= last)
    statement = select(ProductionPlan).where(*conditions)
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        plans = list(session.scalars(
            statement
            .order_by(*plan_ordering(sort_by, sort_direction))
            .offset((page - 1) * page_size)
            .limit(page_size)
        ))
        total = session.scalar(select(func.count()).select_from(ProductionPlan).where(*conditions)) or 0
        return serialize_plans(session, plans), total


def get_plan(plan_id: int) -> dict:
    with SessionLocal() as session:
        return serialize_plans(session, [load_plan(session, plan_id)])[0]


def get_plan_product_snapshot(plan_id: int, product_id: int, *, department_scope: str | None) -> dict:
    if department_scope is not None:
        raise DomainError("plan_snapshot_access_denied", "生产账号仅可查看所属部门工单", status_code=403)
    with SessionLocal() as session:
        item = session.get(ProductionPlanItem, (plan_id, product_id))
        if item is None:
            raise DomainError("plan_snapshot_not_found", "计划产品快照不存在", status_code=404)
        flow = item.process_flow_snapshot | {'nodes': [
            node | {'label': department_label(node['department_code'], node['label'])}
            if node['type'] == 'department' else node for node in item.process_flow_snapshot['nodes']]}
        return {
            "product_id": item.product_id, "source_version": item.source_version,
            "source_version_value": item.source_version_value,
            "product_name": item.product_name, "factory_code": item.factory_code,
            "customer_code": item.customer_code, "bom_items": item.bom_snapshot,
            "process_flow": flow,
            "department_sequences": department_route_order(ProcessFlowPayload.model_validate(flow)),
        }
