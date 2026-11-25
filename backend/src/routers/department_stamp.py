from modules.department_stamp.api import list_orders

from routers.department_workspace import work_order_router

router = work_order_router('stamp', list_orders)
