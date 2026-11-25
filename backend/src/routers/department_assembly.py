from modules.department_assembly.api import list_orders

from routers.department_workspace import work_order_router

router = work_order_router('assembly', list_orders)
