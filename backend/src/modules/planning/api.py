"""Public API for the unified production plan."""

from modules.planning.cleanup_receipts import receive_cleanup
from modules.planning.commands import (
    change_plan_status,
    change_product_freeze,
    create_plan,
    delete_plan,
    update_plan,
)
from modules.planning.department_ledger import list_department_movements
from modules.planning.department_materials import list_department_materials
from modules.planning.department_reports import (
    export_department_report,
    preview_department_report,
)
from modules.planning.department_todos import department_todos
from modules.planning.document_queries import (
    issued_documents,
    sales_dispatch_records,
    sales_documents,
    sales_summary,
    trace_document,
)
from modules.planning.frozen_transfers import pending_transfers, receive_frozen_transfer
from modules.planning.grinding_assignments import create_assignment
from modules.planning.handoff_documents import (
    act_on_handoff,
    create_movement_handoff,
    create_rework_handoff,
    create_warehouse_handoff,
    list_pending_handoffs,
)
from modules.planning.handoff_feed import list_handoff_feed
from modules.planning.handoffs import get_handoff_options
from modules.planning.material_movements import (
    list_movements,
    record_movement,
)
from modules.planning.material_requests import (
    act_material_request,
    create_material_request,
    list_material_requests,
)
from modules.planning.material_tickets import list_handoff_tickets
from modules.planning.outsourcing_commands import dispatch_outsource, return_outsource
from modules.planning.outsourcing_queries import outsource_receipts
from modules.planning.outsourcing_rework import (
    dispatch_rework_outsource,
    rework_outsource_info,
)
from modules.planning.preparation import preparation_options
from modules.planning.progress import list_production_progress
from modules.planning.purchase_dispatch import (
    create_purchase_dispatch,
    list_purchase_dispatch_targets,
)
from modules.planning.purchasing import (
    create_purchase,
    purchase_materials,
    purchase_work_orders,
    receive_purchase,
)
from modules.planning.qc_worker_queries import (
    worker_assignments as qc_worker_assignments,
)
from modules.planning.qc_worker_queries import worker_workload as qc_worker_workload
from modules.planning.qc_workflow import assign_material as assign_qc_material
from modules.planning.qc_workflow import receipt_rows as qc_receipts
from modules.planning.qc_workflow import receive_material as receive_qc_material
from modules.planning.qc_workflow import save_worker as save_qc_worker
from modules.planning.qc_workflow import workers as qc_workers
from modules.planning.quality_commands import (
    inspect_material,
    qc_source_origin,
    record_rework,
)
from modules.planning.quality_materials import issue_qc_scrap_batch, list_qc_materials
from modules.planning.quality_queries import (
    qc_history,
    qc_repair_targets,
)
from modules.planning.queries import (
    get_plan,
    get_plan_product_design,
    list_order_plan_links,
    list_order_plan_products,
    list_plans,
)
from modules.planning.reports import export_production_report, report_plan_choices
from modules.planning.revocations import revoke_operation
from modules.planning.sales_dispatch import create_sales_dispatch, sales_stock_choices
from modules.planning.scheduling import (
    get_schedule_context,
    update_product_schedule,
    update_work_order_schedule,
)
from modules.planning.warehouse_commands import (
    manual_stock_choices,
    record_manual_stock,
)
from modules.planning.warehouse_dispatch_queries import dispatch_plans, dispatch_targets
from modules.planning.warehouse_queries import (
    department_warehouse_stocks,
    warehouse_picks,
    warehouse_stocks,
)
from modules.planning.work_orders import list_work_orders
from modules.planning.workbench_inventory import plan_stocks, stock_plan_choices
from modules.planning.worker_queries import worker_piecework

dispatch_warehouse = create_warehouse_handoff

__all__ = [
    'act_material_request',
    'act_on_handoff',
    'assign_qc_material',
    'change_plan_status',
    'change_product_freeze',
    'create_assignment',
    'create_material_request',
    'create_movement_handoff',
    'create_plan',
    'create_purchase',
    'create_purchase_dispatch',
    'create_rework_handoff',
    'create_sales_dispatch',
    'delete_plan',
    'department_todos',
    'department_warehouse_stocks',
    'dispatch_outsource',
    'dispatch_plans',
    'dispatch_rework_outsource',
    'dispatch_targets',
    'dispatch_warehouse',
    'export_department_report',
    'export_production_report',
    'get_handoff_options',
    'get_plan',
    'get_plan_product_design',
    'get_schedule_context',
    'inspect_material',
    'issue_qc_scrap_batch',
    'issued_documents',
    'list_department_materials',
    'list_department_movements',
    'list_handoff_feed',
    'list_handoff_tickets',
    'list_material_requests',
    'list_movements',
    'list_order_plan_links',
    'list_order_plan_products',
    'list_pending_handoffs',
    'list_plans',
    'list_production_progress',
    'list_purchase_dispatch_targets',
    'list_qc_materials',
    'list_work_orders',
    'manual_stock_choices',
    'outsource_receipts',
    'pending_transfers',
    'plan_stocks',
    'preparation_options',
    'preview_department_report',
    'purchase_materials',
    'purchase_work_orders',
    'qc_history',
    'qc_receipts',
    'qc_repair_targets',
    'qc_source_origin',
    'qc_worker_assignments',
    'qc_worker_workload',
    'qc_workers',
    'receive_cleanup',
    'receive_frozen_transfer',
    'receive_purchase',
    'receive_qc_material',
    'record_manual_stock',
    'record_movement',
    'record_rework',
    'report_plan_choices',
    'return_outsource',
    'revoke_operation',
    'rework_outsource_info',
    'sales_dispatch_records',
    'sales_documents',
    'sales_stock_choices',
    'sales_summary',
    'save_qc_worker',
    'stock_plan_choices',
    'trace_document',
    'update_plan',
    'update_product_schedule',
    'update_work_order_schedule',
    'warehouse_picks',
    'warehouse_stocks',
    'worker_piecework',
]
