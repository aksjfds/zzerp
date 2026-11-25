from modules.department_laser.api import list_orders

from routers.department_workspace import work_order_router

router = work_order_router('laser', list_orders)
