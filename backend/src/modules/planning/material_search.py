"""Search material identities without changing scoped balances or pagination."""

from datetime import datetime, time

from domain.time import BUSINESS_TIMEZONE
from sqlalchemy import or_, select

from modules.engineering.model_api import Product
from modules.errors import DomainError
from modules.planning.persistence import (
    DepartmentWorkOrder,
    PlanProductRoute,
    ProductionPlan,
)


def matching_material_orders(keyword="", plan_no="", *, search=""):
    order, route = DepartmentWorkOrder, PlanProductRoute
    term = keyword.strip()
    statement = select(order.id).join(ProductionPlan, ProductionPlan.id == order.production_plan_id).join(
        Product, Product.id == order.product_id
    ).join(route, (route.production_plan_id == order.production_plan_id) & (route.plan_item_id == order.plan_item_id)
        & (route.material_node_id == order.material_node_id) & (route.department_node_id == order.department_node_id)).where(or_(*[
        field.icontains(term, autoescape=True) for field in (
            Product.factory_code, Product.product_name, route.part_no, route.part_name)
    ]), ProductionPlan.plan_no.icontains(plan_no.strip(), autoescape=True)).correlate(None)
    if search.strip():
        statement = statement.where(or_(*[field.icontains(search.strip(), autoescape=True) for field in (ProductionPlan.plan_no, Product.factory_code, Product.product_name, route.part_no, route.part_name)]))
    return statement


def filter_dates(statement, column, first, last, *, timestamp=False):
    if first and last and first > last:
        raise DomainError('search_date_range', '开始日期不能晚于结束日期')
    if first:
        statement = statement.where(column >= (datetime.combine(first, time.min, BUSINESS_TIMEZONE) if timestamp else first))
    if last:
        statement = statement.where(column <= (datetime.combine(last, time.max, BUSINESS_TIMEZONE) if timestamp else last))
    return statement
