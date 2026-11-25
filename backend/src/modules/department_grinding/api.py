from modules.planning.api import (
    create_assignment,
    list_work_orders,
    worker_piecework,
)

__all__ = [
    'create_assignment',
    'list_orders',
    'worker_piecework',
]


def list_orders(page, page_size, *, department_scope, order_no=None, product_keyword=None):
    return list_work_orders(page, page_size, department_scope=department_scope, department_code='grinding',
                            order_no=order_no, product_keyword=product_keyword)
