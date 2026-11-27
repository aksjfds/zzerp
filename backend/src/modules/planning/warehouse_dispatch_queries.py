"""Warehouse chooses confirmed plans and direct successors without assignments."""
from database import SessionLocal
from domain.warehouse import finished_source_units, material_stock_key
from sqlalchemy import select

from modules.errors import DomainError
from modules.organization.read_api import department_names, is_warehouse
from modules.planning.current_records import select_current
from modules.planning.persistence import (
    DepartmentHandoffTicket,
    DepartmentWorkOrder,
    ProductionPlan,
    ProductionPlanItem,
    QcReworkEvent,
    WarehouseLot,
)
from modules.planning.snapshots import snapshot_context
from modules.planning.warehouse_stock import lot_balances


def dispatch_lot(session, lot_id, scope):
    if not is_warehouse(scope):
        raise DomainError('warehouse_dispatch_scope', '仅仓库可选择出料目标', status_code=403)
    lot = session.scalar(select_current(WarehouseLot).where(WarehouseLot.id == lot_id))
    if lot is None or lot.stock_location != 'transit':
        raise DomainError('warehouse_stock_missing', '有效半成品库存不存在', status_code=404)
    return lot


def route_targets(session, lot, plan_id):
    if lot.cleanup_handoff_id is not None:
        document = session.get(DepartmentHandoffTicket, lot.cleanup_handoff_id)
        event = session.get(QcReworkEvent, document.rework_event_id) if document.kind == 'rework' else None
        if event is None or event.unrepaired_quantity > 0:
            return []
    plan = session.get(ProductionPlan, plan_id)
    item = session.get(ProductionPlanItem, (plan_id, lot.product_id))
    if plan is None or plan.status != 'confirmed' or item is None or item.freeze_note is not None or item.version != lot.version:
        return []
    context = snapshot_context(item)
    orders = list(session.scalars(select(DepartmentWorkOrder).where(DepartmentWorkOrder.production_plan_id == plan_id,
        DepartmentWorkOrder.product_id == lot.product_id).order_by(DepartmentWorkOrder.id)))
    by_key = {(row.material_node_id, row.department_node_id): row for row in orders}
    names = department_names(session)
    balances = lot_balances()
    available = int(session.scalar(select_current(balances.c.available).where(balances.c.lot_id == lot.id)) or 0)
    result = []
    checkpoint = (lot.completed_material_node_id, lot.completed_department_node_id)
    checkpoints = [key for key in by_key if material_stock_key(context, key[0]) == lot.material_key
        and (key == checkpoint or (checkpoint not in by_key and context['departments'][key[1]] == lot.completed_department_code))]
    sources = set()
    for key in checkpoints:
        warehouses = {next_key for next_key in context['routes'].successors.get(key, ())
                      if context['departments'][next_key[1]] == 'warehouse'}
        sources.update(warehouses or {key})
    for source_key in sorted(sources):
        source = by_key.get(source_key)
        if source is None:
            continue
        for key in sorted(context['routes'].successors.get((source.material_node_id, source.department_node_id), ())):
            target = by_key.get(key)
            if target is None:
                continue
            code = context['departments'][target.department_node_id]
            if code in {'warehouse', 'purchase'}:
                continue
            factor = finished_source_units(context, source.material_node_id) if code == 'finished' else 1
            result.append({'target_order_id': target.id, 'warehouse_order_id': source.id, 'department': f"{names[code]} · 第{context['department_occurrences'][key]}次（来源{names[context['departments'][source.department_node_id]]}）",
                'source_department': names['warehouse'], 'material': context['materials'][source.material_node_id],
                'is_finished': code == 'finished', 'source_units_per_item': factor, 'available_quantity': str(max(available, 0) // factor)})
    return result


def dispatch_plans(lot_id, keyword, *, department_scope):
    with SessionLocal() as session:
        lot = dispatch_lot(session, lot_id, department_scope)
        plans = session.scalars(select(ProductionPlan).join(ProductionPlanItem,
            ProductionPlanItem.production_plan_id == ProductionPlan.id).where(ProductionPlan.status == 'confirmed',
                ProductionPlanItem.product_id == lot.product_id, ProductionPlanItem.version == lot.version,
                ProductionPlanItem.freeze_note.is_(None), ProductionPlan.plan_no.icontains(keyword.strip(), autoescape=True)
                ).order_by(ProductionPlan.id.desc()).limit(50))
        return [{'id': plan.id, 'plan_no': plan.plan_no} for plan in plans if route_targets(session, lot, plan.id)]


def dispatch_targets(lot_id, plan_id, *, department_scope):
    with SessionLocal() as session:
        return route_targets(session, dispatch_lot(session, lot_id, department_scope), plan_id)
