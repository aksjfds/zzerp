from domain.time import business_iso
from sqlalchemy import select

from modules.customer_orders.order_api import order_numbers, order_source_records
from modules.engineering.product_reference_api import product_design_values
from modules.planning.completion import plan_completion
from modules.planning.execution_history import plans_with_execution_history
from modules.planning.persistence import (
    ProductionPlanItem,
)
from modules.planning.plan_design import item_key, plan_items
from modules.planning.preparation import preparation_details
from modules.sales.customer_api import customer_names_by_ids


def serialize_plans(session, plans) -> list[dict]:
    if not plans:
        return []
    items = list(session.scalars(select(ProductionPlanItem)
        .where(ProductionPlanItem.production_plan_id.in_({plan.id for plan in plans}))
        .order_by(ProductionPlanItem.plan_item_id)))
    preparation_items = plan_items(session, {item_key(item) for item in items if item.preparation_parts}, with_design=True)
    started = plans_with_execution_history(session, {plan.id for plan in plans})
    frozen_plans = {item.production_plan_id for item in items if item.freeze_note is not None}
    completed, parts_completed = plan_completion(session, {plan.id for plan in plans if plan.confirmed_at is not None})
    order_sources = order_source_records(session, {plan.customer_order_id for plan in plans if plan.customer_order_id is not None})
    plan_orders = {plan.id: plan.customer_order_id for plan in plans}
    by_plan = {}
    for item in items:
        parts = preparation_details(*product_design_values(preparation_items[item_key(item)].design_version), item.preparation_parts) if item.preparation_parts else []
        source = order_sources.get(plan_orders[item.production_plan_id], {})
        by_plan.setdefault(item.production_plan_id, []).append({
            'plan_item_id': item.plan_item_id, 'customer_order_item_id': item.customer_order_item_id,
            'order_appearance': source.get('appearances', {}).get(item.customer_order_item_id),
            'order_product_name': source.get('product_names', {}).get(item.customer_order_item_id),
            "product_id": item.product_id, "product_name": item.product_name,
            "preparation_parts": [part | {"completed_quantity": parts_completed.get((*item_key(item), part["part_node_id"]), 0)} for part in parts],
            "factory_code": item.factory_code, "version": item.version,
            "version_value": item.version_value,
            "customer_code": item.customer_code, "order_quantity": source.get('quantities', {}).get(item.customer_order_item_id),
            "plan_quantity": item.plan_quantity,
            "completed_quantity": str(completed.get(item_key(item), 0)),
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
