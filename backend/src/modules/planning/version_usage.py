"""Engineering write protection from plans that retain their confirmation."""

from domain.time import business_iso
from sqlalchemy import select

from modules.planning.persistence import ProductionPlan, ProductionPlanItem
from modules.planning.plan_design import validate_version_production_routes as validate_version_production_routes


def locked_product_versions(session, product_id: int) -> set[int]:
    return set(session.scalars(select(ProductionPlanItem.version).join(
        ProductionPlan, ProductionPlan.id == ProductionPlanItem.production_plan_id,
    ).where(ProductionPlanItem.product_id == product_id, ProductionPlan.confirmed_at.is_not(None)).distinct()))


def version_lock_references(session, product_id: int) -> dict[int, list[dict]]:
    statement = select(
        ProductionPlanItem.version, ProductionPlan.plan_no, ProductionPlan.kind, ProductionPlan.status, ProductionPlan.confirmed_at,
    ).join(ProductionPlan, ProductionPlan.id == ProductionPlanItem.production_plan_id).where(
        ProductionPlanItem.product_id == product_id, ProductionPlan.confirmed_at.is_not(None),
    ).order_by(ProductionPlan.confirmed_at.desc(), ProductionPlan.id.desc())
    grouped: dict[int, list[dict]] = {}
    for version, plan_no, kind, status, confirmed_at in session.execute(statement):
        grouped.setdefault(version, []).append({
            'plan_no': plan_no, 'kind': kind, 'status': status, 'confirmed_at': business_iso(confirmed_at),
        })
    return grouped
