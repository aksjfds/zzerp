from modules.planning.api import (
    dispatch_outsource,
    dispatch_rework_outsource,
    list_work_orders,
    outsource_receipts,
    return_outsource,
    rework_outsource_info,
)

__all__ = [
    'dispatch_outsource',
    'dispatch_rework_outsource',
    'list_orders',
    'outsource_receipts',
    'return_outsource',
    'rework_outsource_info',
]


def list_orders(page, page_size, *, department_scope, plan_no=None, product_keyword=None, date_from=None, date_to=None, table_filters=None):
    return list_work_orders(page, page_size, department_scope=department_scope, department_code='outsource',
                            plan_no=plan_no, product_keyword=product_keyword, date_from=date_from, date_to=date_to, table_filters=table_filters)
