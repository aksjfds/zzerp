from sqlalchemy import select

from domain.production_operations import operating_department
from domain.production_scope import execution_scope, workshop_scope

from modules.errors import DomainError
from modules.planning.persistence import (
    DepartmentWorkOrder,
    ProductionPlan,
    ProductionPlanItem,
)
from modules.planning.plan_design import item_key, route_key, route_references


def requires_warehouse_cleanup(session, order):
    return (session.get(ProductionPlan, order.production_plan_id).status == 'completed'
            or session.get(ProductionPlanItem, item_key(order)).freeze_note is not None)


def require_product_unfrozen(session, order):
    if session.get(ProductionPlan, order.production_plan_id).status == 'completed':
        return
    if session.get(ProductionPlanItem, item_key(order)).freeze_note is not None:
        raise DomainError('plan_product_frozen', '该计划产品已冻结，请先解冻再执行此操作', status_code=409)


def load_scoped_order(session, order_id: int, department_scope: str | None):
    order = session.scalar(select(DepartmentWorkOrder)
                           .join(ProductionPlan, ProductionPlan.id == DepartmentWorkOrder.production_plan_id)
                           .where(DepartmentWorkOrder.id == order_id,
                                  ProductionPlan.status != "draft", ProductionPlan.confirmed_at.is_not(None))
                           .execution_options(populate_existing=True))
    if order is None:
        raise DomainError("department_work_order_not_found", "部门工单不存在", status_code=404)
    route = route_references(session, route_keys={route_key(order)}).get(route_key(order))
    if route is None:
        raise DomainError("department_work_order_route_missing", "工单的计划执行路线不存在", status_code=409)
    if department_scope is not None and operating_department(route.department_code) != department_scope:
        raise DomainError("department_access_denied", "只能操作和查看本部门工单", status_code=403)
    require_execution_target(department_scope, route.execution_target_code)
    return order


def require_execution_target(scope, target_code):
    targets = execution_scope(scope)
    if targets is not None and target_code not in targets:
        raise DomainError('execution_target_denied', '无权办理此执行节点', status_code=403)


def require_workshop(scope, workshop_code):
    allowed = workshop_scope(scope)
    if allowed is not None and workshop_code not in allowed:
        raise DomainError('workshop_denied', '无权办理此车间的派工记录', status_code=403)


def load_material_order(session, order_id, department_scope):
    if department_scope != 'warehouse':
        return load_scoped_order(session, order_id, department_scope)
    order = load_scoped_order(session, order_id, department_scope)
    route = route_references(session, route_keys={route_key(order)})[route_key(order)]
    if route.department_code not in {'warehouse', 'purchase', 'finished'}:
        raise DomainError('department_access_denied', '仓库只能处理仓库、外购及成品入库节点的物料', status_code=403)
    return order
