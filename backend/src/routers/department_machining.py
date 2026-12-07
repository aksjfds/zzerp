from modules.department_machining.api import list_orders

from routers.department_workspace import work_order_router

router = work_order_router('machining', list_orders)
