"""Engineering write protection from plans that retain their confirmation."""

from sqlalchemy import select

from modules.planning.persistence import ProductionPlan, ProductionPlanItem


def locked_product_versions(session, product_id: int) -> set[int]:
    return set(session.scalars(select(ProductionPlanItem.version).join(
        ProductionPlan, ProductionPlan.id == ProductionPlanItem.production_plan_id,
    ).where(ProductionPlanItem.product_id == product_id, ProductionPlan.confirmed_at.is_not(None)).distinct()))
