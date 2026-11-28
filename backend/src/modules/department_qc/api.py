from modules.planning.api import (
    assign_qc_material,
    inspect_material,
    issue_qc_scrap_batch,
    list_qc_materials,
    list_work_orders,
    qc_history,
    qc_receipts,
    qc_repair_targets,
    qc_source_origin,
    qc_worker_assignments,
    qc_worker_workload,
    qc_workers,
    receive_qc_material,
    save_qc_worker,
)

__all__ = [
    'assign_qc_material',
    'inspect_material',
    'issue_qc_scrap_batch',
    'list_orders',
    'list_qc_materials',
    'qc_history',
    'qc_receipts',
    'qc_repair_targets',
    'qc_source_origin',
    'qc_worker_assignments',
    'qc_worker_workload',
    'qc_workers',
    'receive_qc_material',
    'save_qc_worker',
]


def list_orders(page, page_size, *, department_scope, plan_no=None, product_keyword=None, date_from=None, date_to=None, table_filters=None):
    return list_work_orders(page, page_size, department_scope=department_scope, department_code='qc',
                            plan_no=plan_no, product_keyword=product_keyword, date_from=date_from, date_to=date_to, table_filters=table_filters)
