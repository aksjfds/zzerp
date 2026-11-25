"""Read the stock facts belonging to a single production order."""

from collections import defaultdict

from database import SessionLocal
from domain.time import BUSINESS_TIMEZONE
from sqlalchemy import func, select
from sqlalchemy.orm import aliased

from modules.errors import DomainError
from modules.organization.read_api import department_names
from modules.planning.current_records import select_current
from modules.planning.persistence import (
    DepartmentHandoffTicket,
    DepartmentWorkOrder,
    DepartmentWorkOrderMovement,
    PlanFinishedStockAllocation,
    PlanMaterialStockAllocation,
    ProductionPlanItem,
    SalesShipment,
    SalesShipmentAllocation,
    WarehouseAllocation,
    WarehouseLot,
    WarehousePick,
)
from modules.planning.plan_stock import material_stock_labels
from modules.planning.queries import load_plan
from modules.planning.snapshots import (
    material_labels,
    route_key,
    route_references,
    snapshot_context,
)
from modules.planning.warehouse_stock import assignment_usage


def finished_details(session, plan):
    consumed = dict(session.execute(select(SalesShipmentAllocation.lot_id, func.sum(SalesShipmentAllocation.reserved_quantity))
        .join(SalesShipment, SalesShipment.id == SalesShipmentAllocation.shipment_id)
        .where(SalesShipment.production_plan_id == plan.id)
        .group_by(SalesShipmentAllocation.lot_id)).all())
    lots = defaultdict(list)
    for allocation, created_at in session.execute(select(PlanFinishedStockAllocation, WarehouseLot.created_at)
        .join(WarehouseLot, WarehouseLot.id == PlanFinishedStockAllocation.lot_id)
        .where(PlanFinishedStockAllocation.production_plan_id == plan.id).order_by(PlanFinishedStockAllocation.lot_id)):
        shipped = int(consumed.get(allocation.lot_id, 0))
        remaining = allocation.quantity - shipped
        locked = remaining if plan.status == 'confirmed' else 0
        lots[allocation.product_id].append({
            'lot_id': allocation.lot_id, 'arrival_date': created_at.astimezone(BUSINESS_TIMEZONE).date().isoformat(),
            'reserved_quantity': allocation.quantity, 'shipped_quantity': shipped,
            'locked_quantity': locked, 'released_quantity': remaining - locked,
        })
    items = session.scalars(select(ProductionPlanItem).where(
        ProductionPlanItem.production_plan_id == plan.id, ProductionPlanItem.finished_stock_quantity > 0)
        .order_by(ProductionPlanItem.product_id))
    return [{'product_id': item.product_id, 'product': f'{item.factory_code} · {item.product_name}',
             'version': item.source_version_value, 'requested_quantity': item.finished_stock_quantity,
             'lots': lots[item.product_id]} for item in items]


def material_locks(session, plan):
    allocation = PlanMaterialStockAllocation
    usage = assignment_usage()
    rows = session.execute(select(allocation, WarehouseLot, ProductionPlanItem, func.coalesce(usage.c.quantity, 0))
        .select_from(allocation).join(WarehouseLot, WarehouseLot.id == allocation.lot_id)
        .join(ProductionPlanItem, (ProductionPlanItem.production_plan_id == allocation.production_plan_id)
              & (ProductionPlanItem.product_id == allocation.product_id))
        .outerjoin(usage, usage.c.assignment_id == allocation.id)
        .where(allocation.production_plan_id == plan.id, allocation.quantity > 0)
        .order_by(allocation.product_id, allocation.lot_id, allocation.id))
    names = {}
    result = []
    for reserved, lot, item, issued in rows:
        if item.product_id not in names:
            names[item.product_id] = material_stock_labels(snapshot_context(item))
        used = min(reserved.quantity, int(issued))
        remaining = reserved.quantity - used
        locked = remaining if plan.status == 'confirmed' else 0
        result.append({'assignment_id': reserved.id, 'lot_id': lot.id, 'product': f'{item.factory_code} · {item.product_name}',
            'material': names[item.product_id].get(lot.material_key, lot.material_label or lot.material_key), 'reserved_quantity': str(reserved.quantity),
            'used_quantity': str(used), 'locked_quantity': str(locked), 'released_quantity': str(remaining - locked)})
    return result


def material_details(session, plan_id, page, page_size):
    scope = aliased(DepartmentWorkOrder)
    allocation, pick, issue = WarehouseAllocation, WarehousePick, DepartmentWorkOrderMovement
    source_id = func.coalesce(pick.route_warehouse_order_id, issue.work_order_id)
    target_id = func.coalesce(pick.target_order_id, DepartmentHandoffTicket.target_work_order_id)
    statement = select_current(allocation.id, allocation.lot_id, allocation.quantity,
            source_id.label('source_id'), target_id.label('target_id')
        ).select_from(allocation).outerjoin(pick, pick.id == allocation.pick_id
        ).outerjoin(issue, issue.id == allocation.issue_movement_id
        ).outerjoin(DepartmentHandoffTicket, DepartmentHandoffTicket.issue_movement_id == issue.id
        ).join(scope, scope.id == func.coalesce(target_id, source_id)
        ).where(scope.production_plan_id == plan_id)
    total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
    rows = session.execute(statement.order_by(allocation.id.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    if not rows:
        return [], total
    labels = material_labels(session, {row.source_id for row in rows})
    targets = list(session.scalars(select(DepartmentWorkOrder).where(
        DepartmentWorkOrder.id.in_({row.target_id for row in rows if row.target_id is not None}))))
    routes = route_references(session, route_keys={route_key(target) for target in targets})
    names = department_names(session, {route.department_code for route in routes.values()})
    destinations = {target.id: names[routes[route_key(target)].department_code] for target in targets}
    return [{'allocation_id': row.id, 'lot_id': row.lot_id,
             'product': f"{labels[row.source_id]['factory_code']} · {labels[row.source_id]['product_name']}",
             'material': labels[row.source_id]['material_name'], 'target_department': destinations.get(row.target_id),
             'quantity': str(row.quantity)} for row in rows], total


def plan_stock_details(plan_id, page, page_size, *, department_scope):
    if department_scope is not None:
        raise DomainError('plan_stock_scope', '只有业务账号可以查看订单库存抵扣', status_code=403)
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        plan = load_plan(session, plan_id)
        materials, total = material_details(session, plan.id, page, page_size)
        return {'finished': finished_details(session, plan), 'material_locks': material_locks(session, plan),
                'material_uses': materials, 'material_total': total}
