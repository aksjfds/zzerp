from modules.department_cnc.api import list_orders

from routers.department_workspace import work_order_router

router = work_order_router('cnc', list_orders)
