"""Physical lots and precise shared-pool balances."""

from domain.warehouse import finished_stock_key, material_stock_key
from sqlalchemy import func

from modules.errors import DomainError
from modules.planning.current_records import select_current
from modules.planning.persistence import (
    DepartmentHandoffTicket,
    DepartmentWorkOrder,
    DepartmentWorkOrderMovement,
    PlanFinishedStockAllocation,
    PlanMaterialStockAllocation,
    ProductionPlan,
    ProductionPlanItem,
    SalesShipment,
    SalesShipmentAllocation,
    WarehouseAllocation,
    WarehouseLot,
    WarehousePick,
)
from modules.planning.stock_metadata import stock_metadata


def warehouse_source_keys(context, target_key):
    return {key for key, successors in context['routes'].successors.items()
            if key != target_key and target_key in successors and context['departments'][key[1]] in {'warehouse', 'purchase'}}


def create_warehouse_lot(session, order, movement, context):
    if movement.input_material_node_id != order.material_node_id:
        raise DomainError('warehouse_whole_material_required', '仓库入库必须与工单物料一致，装配体须整套入库')
    finished = context['departments'][order.department_node_id] == 'finished'
    item = session.get(ProductionPlanItem, (order.production_plan_id, order.product_id)) if finished else None
    issue = session.scalar(select_current(DepartmentWorkOrderMovement).join(DepartmentHandoffTicket,
        DepartmentHandoffTicket.issue_movement_id == DepartmentWorkOrderMovement.id)
        .where(DepartmentHandoffTicket.id == movement.ticket_id)) if movement.ticket_id else None
    session.add(WarehouseLot(warehouse_order_id=order.id,
        **stock_metadata(session, session.get(DepartmentWorkOrder, issue.work_order_id) if issue else order, context),
        processing_status=issue.processing_status if issue else None,
        source_department_code=(issue.source_department_code or context['departments'][
            session.get(DepartmentWorkOrder, issue.work_order_id).department_node_id]) if issue else context['departments'][order.department_node_id],
        finished_version=item.source_version if finished else None,
        finished_version_value=item.source_version_value if finished else '', receipt_movement_id=movement.id,
        product_id=order.product_id, material_key=finished_stock_key(order.product_id, item.source_version) if finished else material_stock_key(context, order.material_node_id), quantity=movement.quantity,
        stock_location='finished' if finished else 'transit'))
    session.flush()



def create_scrap_lot(session, order, movement, context):
    session.add(WarehouseLot(scrap_issue_id=movement.id, warehouse_order_id=order.id,
        **stock_metadata(session, order, context),
        source_department_code='qc', processing_status=movement.note or '质检报废',
        product_id=order.product_id, material_key=material_stock_key(context, order.material_node_id),
        quantity=movement.quantity, stock_location='scrap'))
    session.flush()



def finished_reservations():
    spent = (select_current(SalesShipmentAllocation.lot_id, SalesShipment.production_plan_id,
        func.sum(SalesShipmentAllocation.reserved_quantity).label('quantity'))
        .join(SalesShipment, SalesShipment.id == SalesShipmentAllocation.shipment_id)
        .group_by(SalesShipmentAllocation.lot_id, SalesShipment.production_plan_id)).subquery()
    return (select_current(PlanFinishedStockAllocation.lot_id,
        func.sum(PlanFinishedStockAllocation.quantity - func.coalesce(spent.c.quantity, 0)).label('quantity'))
        .outerjoin(spent, (spent.c.lot_id == PlanFinishedStockAllocation.lot_id)
            & (spent.c.production_plan_id == PlanFinishedStockAllocation.production_plan_id))
        .join(ProductionPlan,
        ProductionPlan.id == PlanFinishedStockAllocation.production_plan_id)
        .where(ProductionPlan.status == 'confirmed')
        .group_by(PlanFinishedStockAllocation.lot_id)).subquery()


def shipment_lot_totals():
    return select_current(SalesShipmentAllocation.lot_id,
        func.sum(SalesShipmentAllocation.quantity).label('quantity'),
        func.sum(SalesShipmentAllocation.reserved_quantity).label('reserved_quantity')
        ).group_by(SalesShipmentAllocation.lot_id).subquery()


def has_shipped_stock(session, lot_ids):
    return bool(lot_ids) and session.scalar(select_current(SalesShipmentAllocation.lot_id)
        .where(SalesShipmentAllocation.lot_id.in_(lot_ids)).limit(1)) is not None


def has_finished_reservations(session, lot_ids):
    if not lot_ids:
        return False
    reserved = finished_reservations()
    return session.scalar(select_current(reserved.c.lot_id).where(reserved.c.lot_id.in_(lot_ids),
                                                                reserved.c.quantity > 0).limit(1)) is not None


def material_usage():
    allocation, pick, issue = WarehouseAllocation, WarehousePick, DepartmentWorkOrderMovement
    return (select_current(allocation.lot_id, DepartmentWorkOrder.production_plan_id,
        func.sum(allocation.quantity).label('quantity')).select_from(allocation)
        .outerjoin(pick, pick.id == allocation.pick_id)
        .outerjoin(issue, issue.id == allocation.issue_movement_id)
        .join(DepartmentWorkOrder, DepartmentWorkOrder.id == func.coalesce(pick.target_order_id, issue.work_order_id))
        .group_by(allocation.lot_id, DepartmentWorkOrder.production_plan_id)).subquery()


def assignment_usage():
    return (select_current(WarehousePick.material_assignment_id.label('assignment_id'),
        func.sum(WarehousePick.quantity).label('quantity')).group_by(WarehousePick.material_assignment_id)).subquery()


def material_reservations(usage=None):
    if usage is None:
        usage = material_usage()
    reserve = PlanMaterialStockAllocation
    reserved = (select_current(reserve.lot_id, reserve.production_plan_id,
        func.sum(reserve.quantity).label('quantity')).group_by(reserve.lot_id, reserve.production_plan_id)).subquery()
    return (select_current(reserved.c.lot_id, reserved.c.production_plan_id,
        func.greatest(reserved.c.quantity - func.coalesce(usage.c.quantity, 0), 0).label('quantity'))
        .select_from(reserved).join(ProductionPlan, ProductionPlan.id == reserved.c.production_plan_id)
        .outerjoin(usage, (usage.c.lot_id == reserved.c.lot_id) & (usage.c.production_plan_id == reserved.c.production_plan_id))
        .where(ProductionPlan.status == 'confirmed')).subquery()


def has_material_reservations(session, lot_ids):
    if not lot_ids:
        return False
    reservations = material_reservations()
    return session.scalar(select_current(reservations.c.lot_id).where(
        reservations.c.lot_id.in_(lot_ids), reservations.c.quantity > 0).limit(1)) is not None


def lot_balances():
    shipped = shipment_lot_totals()
    reserved = finished_reservations()
    usage = material_usage()
    occupied = material_reservations(usage)
    material = select_current(occupied.c.lot_id, func.sum(occupied.c.quantity).label('quantity')).group_by(occupied.c.lot_id).subquery()
    allocated = select_current(usage.c.lot_id, func.sum(usage.c.quantity).label('quantity')).group_by(usage.c.lot_id).subquery()
    total_reserved = func.coalesce(reserved.c.quantity, 0) + func.coalesce(material.c.quantity, 0)
    return (select_current(WarehouseLot.id.label('lot_id'), WarehouseLot.warehouse_order_id.label('order_id'),
        WarehouseLot.frozen_issue_id,
        WarehouseLot.product_id, WarehouseLot.material_key, WarehouseLot.stock_location, WarehouseLot.finished_version, WarehouseLot.finished_version_value, WarehouseLot.created_at.label('arrived_at'),
        total_reserved.label('reserved_quantity'),
        (WarehouseLot.quantity - func.coalesce(allocated.c.quantity, 0) - total_reserved
         - func.coalesce(shipped.c.quantity, 0)).label('available'))
        .select_from(WarehouseLot).outerjoin(allocated, allocated.c.lot_id == WarehouseLot.id)
        .outerjoin(material, material.c.lot_id == WarehouseLot.id)
        .outerjoin(reserved, reserved.c.lot_id == WarehouseLot.id)
        .outerjoin(shipped, shipped.c.lot_id == WarehouseLot.id)).subquery()


def material_available(balances, plan_id):
    reserved = material_reservations()
    own = select_current(reserved.c.quantity).where(
        reserved.c.lot_id == balances.c.lot_id, reserved.c.production_plan_id == plan_id).scalar_subquery()
    return func.coalesce(own, 0)


def pool_quantities(session, product_id, material_keys, plan_id):
    if not material_keys:
        return {}
    balances = lot_balances()
    capacity = balances.c.available + material_available(balances, plan_id)
    return {key: int(quantity) for key, quantity in session.execute(select_current(balances.c.material_key,
        func.sum(capacity)).where(balances.c.product_id == product_id,
        balances.c.material_key.in_(material_keys), balances.c.stock_location == 'transit',
        balances.c.frozen_issue_id.is_(None)).group_by(balances.c.material_key))}


def warehouse_dispatched(session, order_ids):
    if not order_ids:
        return {}
    return {order_id: int(quantity) for order_id, quantity in session.execute(
        select_current(WarehouseLot.warehouse_order_id, func.sum(WarehouseAllocation.quantity))
        .join(WarehouseAllocation, WarehouseAllocation.lot_id == WarehouseLot.id)
        .where(WarehouseLot.warehouse_order_id.in_(order_ids)).group_by(WarehouseLot.warehouse_order_id))}


def lock_available_lots(session, product_id, material_key, plan_id, *, frozen_lot_id=None):
    eligible = WarehouseLot.frozen_issue_id.is_(None) if frozen_lot_id is None else (
        WarehouseLot.id == frozen_lot_id)
    lots = list(session.scalars(select_current(WarehouseLot).where(WarehouseLot.product_id == product_id,
        WarehouseLot.material_key == material_key, WarehouseLot.stock_location == 'transit', eligible)
        .order_by(WarehouseLot.id).with_for_update()))
    by_id = {lot.id: lot for lot in lots}
    balances = lot_balances()
    reserved = material_available(balances, plan_id)
    quantities = session.execute(select_current(balances.c.lot_id, balances.c.available, reserved.label('own'))
        .where(balances.c.lot_id.in_(by_id))).all()
    # Consume the order's reserved portions before using any shared balance.
    owned = [(by_id[row.lot_id], int(row.own)) for row in quantities if row.own > 0]
    shared = [(by_id[row.lot_id], int(row.available)) for row in quantities if row.available > 0 and frozen_lot_id is None]
    return sorted(owned, key=lambda pair: pair[0].id) + sorted(shared, key=lambda pair: pair[0].id)


def allocate_lots(session, pick, lots, *, issue=False):
    remaining = pick.quantity
    allocated = {}
    for lot, available in lots:
        quantity = min(remaining, available)
        if quantity > 0:
            allocated[lot.id] = allocated.get(lot.id, 0) + quantity
            remaining -= quantity
        if remaining == 0:
            break
    for lot_id, quantity in allocated.items():
        session.add(WarehouseAllocation(pick_id=None if issue else pick.id,
            issue_movement_id=pick.id if issue else None, lot_id=lot_id, quantity=quantity))
