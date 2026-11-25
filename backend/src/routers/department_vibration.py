from modules.department_vibration.api import list_orders

from routers.department_workspace import work_order_router

router = work_order_router('vibration', list_orders)
