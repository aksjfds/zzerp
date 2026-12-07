from modules.planning.api import list_work_orders


def list_orders(page, page_size, *, department_scope, plan_no=None, product_keyword=None, date_from=None, date_to=None, table_filters=None):
    return list_work_orders(page, page_size, department_scope=department_scope, department_code='machining',
                            plan_no=plan_no, product_keyword=product_keyword, date_from=date_from, date_to=date_to, table_filters=table_filters)
