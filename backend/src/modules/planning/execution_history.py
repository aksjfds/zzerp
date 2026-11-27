"""Production facts that permanently protect an order's work orders."""

from sqlalchemy import select, union_all

from modules.planning.persistence import (
    DepartmentWorkOrder,
    DepartmentWorkOrderMovement,
    GrindingAssignment,
    PurchaseOrder,
    QcAssignment,
    QcInspection,
    QcReceipt,
    WarehousePick,
)


def plans_with_execution_history(session, plan_ids):
    if not plan_ids:
        return set()
    sources = [(model, model.work_order_id) for model in (
        DepartmentWorkOrderMovement, GrindingAssignment, PurchaseOrder, QcReceipt, QcAssignment, QcInspection,
    )]
    sources.append((WarehousePick, WarehousePick.target_order_id))
    facts = union_all(*(select(DepartmentWorkOrder.production_plan_id).select_from(model).join(
        DepartmentWorkOrder, DepartmentWorkOrder.id == order_id).where(
        DepartmentWorkOrder.production_plan_id.in_(plan_ids)) for model, order_id in sources)).subquery()
    return set(session.scalars(select(facts.c.production_plan_id).distinct()))
