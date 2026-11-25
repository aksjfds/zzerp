"""Authoritative table ownership for the modular monolith."""

TABLE_OWNERS = {
    'qc_worker': 'planning',
    'qc_receipt': 'planning',
    'qc_assignment': 'planning',
    "sales_shipment": "planning",
    "sales_shipment_item": "planning",
    "sales_shipment_allocation": "planning",
    "grinding_assignment": "planning",
    "plan_finished_stock_allocation": "planning",
    "plan_material_stock_allocation": "planning",
    'grinding_worker': 'grinding',
    'grinding_process': 'grinding',
    'purchase_order': 'planning',
    'purchase_receipt': 'planning',
    "outsource_dispatch": "planning",
    "outsource_return": "planning",
    "users": "identity",
    "user_sessions": "identity",
    "customer": "sales",
    "product": "engineering",
    "product_version": "engineering",
    "product_bom": "engineering",
    "product_process_flow": "engineering",
    "production_department": "organization",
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
    "qc_inspection": "planning",
    "qc_repair_case": "planning",
    "qc_rework_event": "planning",
}


def table_owner(table_name: str) -> str:
    try:
        return TABLE_OWNERS[table_name]
    except KeyError as exc:
        raise LookupError(f"Table has no module owner: {table_name}") from exc
