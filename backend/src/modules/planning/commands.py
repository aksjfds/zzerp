from database import SessionLocal
from domain.time import business_now, utc_now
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
    PlanProductRoute,
    ProductionPlan,
    ProductionPlanItem,
)
from modules.planning.plan_design import lock_plan_products, prepare_plan_references
from modules.planning.queries import load_plan
from modules.planning.serializers import serialize_plans
from modules.planning.work_orders import rebuild_work_orders


def ensure_revision(plan: ProductionPlan, expected_revision: int) -> None:
    if plan.revision != expected_revision:
        raise DomainError(
            "production_plan_revision_conflict",
            "生产计划已被其他用户更新，请重新加载",
            status_code=409,
        )


def create_plan_items(session, plan, items, references):
    for item in items:
        session.add(ProductionPlanItem(production_plan_id=plan.id, customer_order_id=plan.customer_order_id,
            product_id=item.product_id, plan_quantity=item.plan_quantity, **references[item.product_id]))
    session.flush()




def change_product_freeze(plan_id: int, product_id: int, payload: ProductFreezeUpdate) -> dict:
    with SessionLocal.begin() as session:
        plan = load_plan(session, plan_id, for_update=True)
        ensure_revision(plan, payload.expected_revision)
        if plan.kind != 'order':
            raise DomainError('stock_plan_freeze_forbidden', '备料计划不支持冻结或解冻产品', status_code=409)
        if plan.status != 'confirmed':
            raise DomainError('product_freeze_plan_status', '仅已确认计划可以冻结或解冻产品', status_code=409)
        item = session.get(ProductionPlanItem, (plan.id, product_id))
        if item is None:
            raise DomainError('plan_product_not_found', '该产品不在此计划内', status_code=404)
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
    if constraint == "uq_production_plan_no":
        raise DomainError(
            "production_plan_no_conflict", "计划号已存在", status_code=409,
            path="plan_no",
        ) from exc
    raise exc


def create_plan(payload: ProductionPlanCreate) -> dict:
    try:
        with SessionLocal.begin() as session:
            references = prepare_plan_references(session, payload)
            values = payload.model_dump(exclude={"items"})
            values['customer_id'] = next(iter(references.values()))['customer_id'] if payload.kind == 'order' else None
            values['plan_no'] = values['plan_no'].strip()
            if not values['plan_no']:
                values['id'] = session.scalar(ProductionPlan.__table__.c.id.default.next_value())
                values['plan_no'] = f'PL{business_now():%y%m%d}{values["id"]:04d}'
            plan = ProductionPlan(**values)
            session.add(plan)
            session.flush()
            create_plan_items(session, plan, payload.items, references)
            return serialize_plans(session, [plan])[0]
    except IntegrityError as exc:
        raise_plan_integrity_error(exc)


def update_plan(plan_id: int, payload: ProductionPlanUpdate) -> dict:
    try:
        with SessionLocal.begin() as session:
            plan = load_plan(session, plan_id, for_update=True)
            ensure_revision(plan, payload.expected_revision)
            if payload.kind != plan.kind or payload.customer_order_id != plan.customer_order_id:
                raise DomainError('plan_source_immutable', '编辑计划不能修改计划类型或关联客户订单', status_code=422)
            if plan.status not in {"draft", "cancelled"}:
                raise DomainError(
                    "production_plan_not_editable", "只有草稿或已取消计划允许修改",
                    status_code=409,
                )

            ensure_plan_without_movements(session, plan.id)
            references = prepare_plan_references(session, payload, plan)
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
            create_plan_items(session, plan, payload.items, references)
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

        now = utc_now()
        if action == "unconfirm":
            frozen = select(ProductionPlanItem.product_id).where(
                ProductionPlanItem.production_plan_id == plan.id, ProductionPlanItem.freeze_note.is_not(None)).limit(1)
            if session.scalar(frozen) is not None:
                raise DomainError('plan_has_frozen_products', '请先解冻计划内的产品，再撤回确认', status_code=409)
            ensure_plan_without_movements(session, plan.id)
            lock_plan_products(session, plan.id)
            session.execute(delete(DepartmentWorkOrder).where(
                DepartmentWorkOrder.production_plan_id == plan.id))
            session.execute(delete(PlanProductRoute).where(PlanProductRoute.production_plan_id == plan.id))
        if action == "confirm":
            lock_plan_products(session, plan.id)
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
        if plan.status not in {"draft", "confirmed", "cancelled"}:
            raise DomainError(
                "production_plan_not_deletable", "当前计划不能删除",
                status_code=409,
            )
        ensure_plan_without_movements(session, plan.id)

        frozen = select(ProductionPlanItem.product_id).where(
            ProductionPlanItem.production_plan_id == plan.id, ProductionPlanItem.freeze_note.is_not(None)).limit(1)
        if session.scalar(frozen) is not None:
            raise DomainError('plan_has_frozen_products', '请先解冻计划内的产品，再删除计划', status_code=409)

        lock_plan_products(session, plan.id)
        session.delete(plan)
