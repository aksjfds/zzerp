"""Authoritative table ownership for the modular monolith."""

TABLE_OWNERS = {
    'material_request': 'planning',
    'customer_order': 'customer_orders', 'customer_order_item': 'customer_orders',
    'qc_receipt': 'planning',
    "workshop_assignment": "planning",
    'workshop_worker': 'organization',
    'workshop_process': 'organization',
    'purchase_order': 'planning',
    'purchase_receipt': 'planning',
    "outsource_dispatch": "planning",
    "outsource_return": "planning",
    "users": "identity",
    "user_sessions": "identity",
    "user_workshop": "identity",
    "customer": "sales",
    "product": "engineering",
    "product_version": "engineering",
    "product_bom": "engineering",
    "product_process_flow": "engineering",
    "production_department": "organization",
    "production_operation": "organization",
    "production_workshop": "organization",
    "production_group": "organization",
    "production_execution_target": "organization",
    "user_execution_target": "identity",
    "product_department_route": "engineering",
    "product_route_component": "engineering",
    "department_work_order": "planning",
    "department_work_order_movement": "planning",
    "department_handoff_ticket": "planning",
    "department_movement_receipt_link": "planning",
    "production_plan": "planning",
    "production_plan_item": "planning",
    "plan_product_route": "planning",
    "warehouse_lot": "planning",
    "warehouse_pick": "planning",
    "warehouse_allocation": "planning",
    "handoff_stock_allocation": "planning",
    "qc_inspection": "planning",
    "qc_repair_case": "planning",
    "qc_rework_event": "planning",
}


def table_owner(table_name: str) -> str:
    try:
        return TABLE_OWNERS[table_name]
    except KeyError as exc:
        raise LookupError(f"Table has no module owner: {table_name}") from exc
