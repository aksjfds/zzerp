from modules.contracts import ModuleDescriptor

MODULE = ModuleDescriptor(
    name="planning",
    public_api="modules.planning.api",
    owns=('qc_worker', 'qc_receipt', 'qc_assignment', "sales_shipment", "sales_shipment_item", "sales_shipment_allocation", "grinding_assignment", "plan_finished_stock_allocation", "plan_material_stock_allocation", "purchase_order", "purchase_receipt", "outsource_dispatch", "outsource_return", "warehouse_lot", "warehouse_pick", "warehouse_allocation", "qc_inspection", "qc_repair_case", "qc_rework_event", "plan_product_route", "production_plan", "production_plan_item", "department_work_order", "department_work_order_movement", "department_handoff_ticket", "department_movement_receipt_link"),
    collaborates_with=("grinding", "engineering", "sales", "organization", "identity"),
    collaboration_apis=(),
)
