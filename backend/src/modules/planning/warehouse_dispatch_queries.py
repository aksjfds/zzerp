"""Warehouse dispatch choices are constrained to business stock assignments."""

from database import SessionLocal
from domain.warehouse import finished_source_units
from sqlalchemy import func, select
from sqlalchemy.orm import aliased

from modules.errors import DomainError
from modules.organization.read_api import department_names, is_warehouse
from modules.planning.current_records import select_current
from modules.planning.persistence import (
    DepartmentWorkOrder,
    PlanMaterialStockAllocation,
    ProductionPlan,
    ProductionPlanItem,
    WarehouseLot,
)
from modules.planning.snapshots import snapshot_context
from modules.planning.warehouse_stock import assignment_usage


def dispatch_lot(session, lot_id, scope):
    if not is_warehouse(scope):
        raise DomainError('warehouse_dispatch_scope', '仅仓库可选择出料目标', status_code=403)
    lot = session.scalar(select_current(WarehouseLot).where(WarehouseLot.id == lot_id))
    if lot is None or lot.stock_location != 'transit':
        raise DomainError('warehouse_stock_missing', '有效半成品库存不存在', status_code=404)
    return lot


def assigned_quantity(session, allocation):
    usage = assignment_usage()
    used = session.scalar(select(usage.c.quantity).where(
        usage.c.assignment_id == allocation.id)) or 0
    return max(allocation.quantity - int(used), 0)


def dispatch_plans(lot_id, keyword, *, department_scope):
    with SessionLocal() as session:
        lot = dispatch_lot(session, lot_id, department_scope)
        usage = assignment_usage()
        statement = select(ProductionPlan.id, ProductionPlan.order_no).join(PlanMaterialStockAllocation,
            PlanMaterialStockAllocation.production_plan_id == ProductionPlan.id).join(ProductionPlanItem,
            (ProductionPlanItem.production_plan_id == ProductionPlan.id) & (ProductionPlanItem.product_id == lot.product_id)
        ).outerjoin(usage, usage.c.assignment_id == PlanMaterialStockAllocation.id).where(
            ProductionPlan.status == 'confirmed', ProductionPlanItem.freeze_note.is_(None),
            PlanMaterialStockAllocation.lot_id == lot.id,
            PlanMaterialStockAllocation.quantity > func.coalesce(usage.c.quantity, 0))
        if keyword:
            pattern = '%' + keyword.strip().replace('!', '!!').replace('%', '!%').replace('_', '!_') + '%'
            statement = statement.where(ProductionPlan.order_no.ilike(pattern, escape='!'))
        return [{'id': plan_id, 'order_no': order_no} for plan_id, order_no in
                session.execute(statement.distinct().order_by(ProductionPlan.id.desc()).limit(50))]


def dispatch_targets(lot_id, plan_id, *, department_scope):
    with SessionLocal() as session:
        lot = dispatch_lot(session, lot_id, department_scope)
        item = session.get(ProductionPlanItem, (plan_id, lot.product_id))
        plan = session.get(ProductionPlan, plan_id)
        if item is None or plan is None or plan.status != 'confirmed' or item.freeze_note is not None:
            return []
        context = snapshot_context(item)
        names = department_names(session)
        usage = assignment_usage()
        target_order, source_order = aliased(DepartmentWorkOrder), aliased(DepartmentWorkOrder)
        remaining_quantity = PlanMaterialStockAllocation.quantity - func.coalesce(usage.c.quantity, 0)
        allocations = session.execute(select(PlanMaterialStockAllocation, target_order, source_order, remaining_quantity)
            .select_from(PlanMaterialStockAllocation).join(target_order, target_order.id == PlanMaterialStockAllocation.target_work_order_id)
            .join(source_order, source_order.id == PlanMaterialStockAllocation.source_work_order_id)
            .outerjoin(usage, usage.c.assignment_id == PlanMaterialStockAllocation.id).where(
            PlanMaterialStockAllocation.production_plan_id == plan_id, PlanMaterialStockAllocation.lot_id == lot.id,
            remaining_quantity > 0).order_by(PlanMaterialStockAllocation.id)).all()
        result = []
        for allocation, target, source, remaining in allocations:
            code = context['departments'][target.department_node_id]
            factor = finished_source_units(context, source.material_node_id) if code == 'finished' else 1
            result.append({'material_assignment_id': allocation.id, 'target_order_id': target.id, 'warehouse_order_id': source.id,
                'department': names[code], 'department_sequence': context['department_sequences'][target.department_node_id],
                'source_department': names['warehouse'], 'material': context['materials'][source.material_node_id],
                'is_finished': code == 'finished', 'source_units_per_item': factor, 'available_quantity': str(remaining // factor)})
        return result
