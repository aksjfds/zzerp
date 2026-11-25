from modules.planning.api import list_work_orders


def list_orders(page, page_size, *, department_scope, order_no=None, product_keyword=None):
    return list_work_orders(page, page_size, department_scope=department_scope, department_code='vibration',
                            order_no=order_no, product_keyword=product_keyword)
