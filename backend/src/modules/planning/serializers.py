from domain.time import business_iso
from sqlalchemy import select
from sqlalchemy.orm import load_only

from modules.customer_orders.order_api import order_numbers, order_source_records
from modules.planning.completion import completed_for_plans, completed_parts
from modules.planning.execution_history import plans_with_execution_history
from modules.planning.persistence import (
    ProductionPlanItem,
)
from modules.sales.customer_api import customer_names_by_ids


def serialize_plans(session, plans) -> list[dict]:
    if not plans:
        return []
    items = list(session.scalars(select(ProductionPlanItem).options(load_only(
            ProductionPlanItem.production_plan_id, ProductionPlanItem.product_id,
            ProductionPlanItem.product_name, ProductionPlanItem.factory_code, ProductionPlanItem.customer_code,
            ProductionPlanItem.freeze_note,
            ProductionPlanItem.preparation_parts,
            ProductionPlanItem.version, ProductionPlanItem.version_value, ProductionPlanItem.plan_quantity))
        .where(ProductionPlanItem.production_plan_id.in_({plan.id for plan in plans}))
        .order_by(ProductionPlanItem.product_id)))
    started = plans_with_execution_history(session, {plan.id for plan in plans})
    frozen_plans = {item.production_plan_id for item in items if item.freeze_note is not None}
    completed = completed_for_plans(session, {plan.id for plan in plans if plan.confirmed_at is not None})
    parts_completed = completed_parts(session, {plan.id for plan in plans})
    order_sources = order_source_records(session, {plan.customer_order_id for plan in plans if plan.customer_order_id is not None})
    plan_orders = {plan.id: plan.customer_order_id for plan in plans}
    by_plan = {}
    for item in items:
        product = item
        by_plan.setdefault(item.production_plan_id, []).append({
            "product_id": item.product_id, "product_name": product.product_name,
            "preparation_parts": [part | {"completed_quantity": parts_completed.get((item.production_plan_id, item.product_id, part["part_node_id"]), 0)} for part in item.preparation_parts],
            "factory_code": product.factory_code, "version": item.version,
            "version_value": item.version_value,
            "customer_code": item.customer_code, "order_quantity": order_sources.get(plan_orders[item.production_plan_id], {}).get('quantities', {}).get(item.product_id),
            "plan_quantity": item.plan_quantity,
            "completed_quantity": str(completed.get((item.production_plan_id, item.product_id), 0)),
            "freeze_note": item.freeze_note,
        })
    customers = customer_names_by_ids(session, {plan.customer_id for plan in plans if plan.customer_id is not None})
    sources = order_numbers(session, {plan.customer_order_id for plan in plans if plan.customer_order_id is not None})
    return [
        {
            "can_edit": plan.status in {'draft', 'cancelled'} and plan.id not in started,
            "can_delete": plan.status in {'draft', 'confirmed', 'cancelled'} and plan.id not in started | frozen_plans,
            "can_unconfirm": plan.status == 'confirmed' and plan.id not in started | frozen_plans,
            "id": plan.id,
            "customer_id": plan.customer_id,
            "customer_name": customers.get(plan.customer_id, '跨客户备料'),
            "kind": plan.kind, "customer_order_id": plan.customer_order_id, "order_no": sources.get(plan.customer_order_id),
            "preparation_type": plan.preparation_type,
            "plan_no": plan.plan_no,
            "order_date": order_sources[plan.customer_order_id]['order_date'].isoformat() if plan.customer_order_id else None,
            "delivery_date": order_sources[plan.customer_order_id]['delivery_date'].isoformat() if plan.customer_order_id else None,
            "items": by_plan.get(plan.id, []),
            "status": plan.status,
            "revision": plan.revision,
            "confirmed_at": business_iso(plan.confirmed_at),
            "confirmed_by": plan.confirmed_by,
            "completed_at": business_iso(plan.completed_at),
            "completed_by": plan.completed_by,
            "created_at": business_iso(plan.created_at),
            "updated_at": business_iso(plan.updated_at),
        }
        for plan in plans
    ]
