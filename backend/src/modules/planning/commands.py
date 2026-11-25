from database import SessionLocal
from domain.time import utc_now
from schemas.planning import (
    ProductFreezeUpdate,
    ProductionPlanCreate,
    ProductionPlanUpdate,
)
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from modules.errors import DomainError
from modules.planning.material_movements import ensure_plan_without_movements
from modules.planning.persistence import (
    DepartmentWorkOrder,
    PlanFinishedStockAllocation,
    PlanMaterialStockAllocation,
    ProductionPlan,
    ProductionPlanItem,
)
from modules.planning.queries import load_plan
from modules.planning.serializers import serialize_plans
from modules.planning.shipments import guard_plan_shipment_history
from modules.planning.snapshots import create_snapshot_routes, prepare_snapshots
from modules.planning.stock_assignments import require_reopen_stock
from modules.planning.work_orders import rebuild_work_orders


def ensure_revision(plan: ProductionPlan, expected_revision: int) -> None:
    if plan.revision != expected_revision:
        raise DomainError(
            "production_plan_revision_conflict",
            "生产计划已被其他用户更新，请重新加载",
            status_code=409,
        )


def create_plan_items(session, plan, items, snapshots):
    for item in items:
        if item.stock_lots or item.finished_stock_quantity:
            raise DomainError('stock_assignment_after_confirmation', '请先确认订单，再通过库存划拨分配库存')
        record = ProductionPlanItem(production_plan_id=plan.id, customer_id=plan.customer_id,
                                    **item.model_dump(exclude={"source_version", "stock_lots"}), **snapshots[item.product_id])
        session.add(record)
        session.flush()
        create_snapshot_routes(session, record)
    session.flush()


def clear_plan_assignments(session, plan_id):
    for model in (PlanMaterialStockAllocation, PlanFinishedStockAllocation):
        session.execute(delete(model).where(model.production_plan_id == plan_id))
    for item in session.scalars(select(ProductionPlanItem).where(ProductionPlanItem.production_plan_id == plan_id)):
        item.finished_stock_quantity = 0
    session.flush()


def change_product_freeze(plan_id: int, product_id: int, payload: ProductFreezeUpdate) -> dict:
    with SessionLocal.begin() as session:
        plan = load_plan(session, plan_id, for_update=True)
        ensure_revision(plan, payload.expected_revision)
        if plan.status != 'confirmed':
            raise DomainError('product_freeze_plan_status', '仅已确认订单可以冻结或解冻产品', status_code=409)
        item = session.get(ProductionPlanItem, (plan.id, product_id))
        if item is None:
            raise DomainError('plan_product_not_found', '该产品不在此订单内', status_code=404)
        if item.freeze_note != payload.freeze_note:
            item.freeze_note = payload.freeze_note
            plan.revision += 1
            plan.updated_at = utc_now()
            session.flush()
        return serialize_plans(session, [plan])[0]


def raise_plan_integrity_error(exc: IntegrityError) -> None:
    constraint = getattr(
        getattr(getattr(exc, "orig", None), "diag", None), "constraint_name", ""
    )
    if constraint == "uq_production_plan_order_no":
        raise DomainError(
            "production_plan_order_no_conflict", "订单号已存在", status_code=409,
            path="order_no",
        ) from exc
    raise exc


def create_plan(payload: ProductionPlanCreate) -> dict:
    try:
        with SessionLocal.begin() as session:
            snapshots = prepare_snapshots(session, payload)
            plan = ProductionPlan(**payload.model_dump(exclude={"items"}))
            session.add(plan)
            session.flush()
            create_plan_items(session, plan, payload.items, snapshots)
            return serialize_plans(session, [plan])[0]
    except IntegrityError as exc:
        raise_plan_integrity_error(exc)


def update_plan(plan_id: int, payload: ProductionPlanUpdate) -> dict:
    try:
        with SessionLocal.begin() as session:
            plan = load_plan(session, plan_id, for_update=True)
            ensure_revision(plan, payload.expected_revision)
            if plan.status not in {"draft", "cancelled"}:
                raise DomainError(
                    "production_plan_not_editable", "只有草稿或已取消计划允许修改",
                    status_code=409,
                )
            guard_plan_shipment_history(session, plan.id, "edit")
            ensure_plan_without_movements(session, plan.id)
            clear_plan_assignments(session, plan.id)
            snapshots = prepare_snapshots(session, payload, plan)
            # Remove old customer-bound details before changing the plan customer.
            session.execute(delete(DepartmentWorkOrder).where(DepartmentWorkOrder.production_plan_id == plan.id))
            session.flush()
            session.execute(delete(ProductionPlanItem).where(ProductionPlanItem.production_plan_id == plan.id))
            for field, value in payload.model_dump(exclude={"expected_revision", "items"}).items():
                setattr(plan, field, value)
            plan.status = "draft"
            plan.confirmed_at = None
            plan.confirmed_by = None
            plan.revision += 1
            plan.updated_at = utc_now()
            session.flush()
            create_plan_items(session, plan, payload.items, snapshots)
            return serialize_plans(session, [plan])[0]
    except IntegrityError as exc:
        raise_plan_integrity_error(exc)


TRANSITIONS = {
    "confirm": ("draft", "confirmed"),
    "unconfirm": ("confirmed", "draft"),
    "complete": ("confirmed", "completed"),
    "reopen": ("completed", "confirmed"),
}


def change_plan_status(
    plan_id: int, action: str, expected_revision: int, actor_username: str,
) -> dict:
    with SessionLocal.begin() as session:
        plan = load_plan(session, plan_id, for_update=True)
        ensure_revision(plan, expected_revision)
        if action == "cancel":
            if plan.status not in {"draft", "confirmed"}:
                raise DomainError("production_plan_invalid_status", "当前计划不能取消", status_code=409)
            target = "cancelled"
        else:
            transition = TRANSITIONS.get(action)
            if transition is None or plan.status != transition[0]:
                raise DomainError("production_plan_invalid_status", "当前计划不允许此操作", status_code=409)
            target = transition[1]
        guard_plan_shipment_history(session, plan.id, action)
        now = utc_now()
        if action == "unconfirm":
            frozen = select(ProductionPlanItem.product_id).where(
                ProductionPlanItem.production_plan_id == plan.id, ProductionPlanItem.freeze_note.is_not(None)).limit(1)
            if session.scalar(frozen) is not None:
                raise DomainError('plan_has_frozen_products', '请先解冻订单内的产品，再撤回确认', status_code=409)
            ensure_plan_without_movements(session, plan.id)
            clear_plan_assignments(session, plan.id)
            session.execute(delete(DepartmentWorkOrder).where(
                DepartmentWorkOrder.production_plan_id == plan.id))
        if action == "confirm":
            rebuild_work_orders(session, plan)
            plan.confirmed_at = now
            plan.confirmed_by = actor_username
        elif action == "unconfirm":
            plan.confirmed_at = None
            plan.confirmed_by = None
        elif action == "complete":
            plan.completed_at = now
            plan.completed_by = actor_username
        elif action == "reopen":
            require_reopen_stock(session, plan)
            plan.completed_at = None
            plan.completed_by = None
        plan.status = target
        plan.revision += 1
        plan.updated_at = now
        session.flush()
        return serialize_plans(session, [plan])[0]


def delete_plan(plan_id: int, expected_revision: int) -> None:
    with SessionLocal.begin() as session:
        plan = load_plan(session, plan_id, for_update=True)
        ensure_revision(plan, expected_revision)
        if plan.status not in {"draft", "cancelled"}:
            raise DomainError(
                "production_plan_not_deletable", "只有草稿或已取消计划允许删除",
                status_code=409,
            )
        ensure_plan_without_movements(session, plan.id)
        guard_plan_shipment_history(session, plan.id, "delete")
        clear_plan_assignments(session, plan.id)
        session.delete(plan)
