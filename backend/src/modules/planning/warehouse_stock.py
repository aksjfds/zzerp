"""Physical lots and precise shared-pool balances."""

from domain.warehouse import finished_stock_key, material_stock_key
from sqlalchemy import case, func

from modules.errors import DomainError
from modules.planning.current_records import select_current
from modules.planning.persistence import (
    DepartmentHandoffTicket,
    DepartmentWorkOrder,
    DepartmentWorkOrderMovement,
    HandoffStockAllocation,
    ProductionPlanItem,
    WarehouseAllocation,
    WarehouseLot,
)
from modules.planning.stock_metadata import stock_metadata


def warehouse_source_keys(context, target_key):
    return {key for key, successors in context['routes'].successors.items()
            if key != target_key and target_key in successors and context['departments'][key[1]] in {'warehouse', 'purchase'}}


def create_warehouse_lot(session, order, movement, context):
    if movement.input_material_node_id != order.material_node_id:
        raise DomainError('warehouse_whole_material_required', '仓库入库必须与工单物料一致，装配体须整套入库')
    finished = context['departments'][order.department_node_id] == 'finished'
    item = session.get(ProductionPlanItem, (order.production_plan_id, order.plan_item_id)) if finished else None
    issue = session.scalar(select_current(DepartmentWorkOrderMovement).join(DepartmentHandoffTicket,
        DepartmentHandoffTicket.issue_movement_id == DepartmentWorkOrderMovement.id)
        .where(DepartmentHandoffTicket.id == movement.ticket_id)) if movement.ticket_id else None
    session.add(WarehouseLot(warehouse_order_id=order.id,
        **stock_metadata(session, session.get(DepartmentWorkOrder, issue.work_order_id) if issue else order, context),
        processing_status=issue.processing_status if issue else None,
        source_department_code=(issue.source_department_code or context['departments'][
            session.get(DepartmentWorkOrder, issue.work_order_id).department_node_id]) if issue else context['departments'][order.department_node_id],
        receipt_movement_id=movement.id,
        product_id=order.product_id, material_key=finished_stock_key(order.product_id, item.version) if finished else material_stock_key(context, order.material_node_id), quantity=movement.quantity,
        stock_location='finished' if finished else 'transit'))
    session.flush()



def create_scrap_lot(session, order, movement, context):
    session.add(WarehouseLot(scrap_issue_id=movement.id, warehouse_order_id=order.id,
        **stock_metadata(session, order, context),
        source_department_code='qc', processing_status=movement.note or '质检报废',
        product_id=order.product_id, material_key=material_stock_key(context, order.material_node_id),
        quantity=movement.quantity, stock_location='scrap'))
    session.flush()





def has_stock_commitments(session, lot_ids):
    if not lot_ids:
        return False
    return session.scalar(stock_commitment_lots(lot_ids).limit(1)) is not None


def stock_commitment_lots(lot_ids):
    ticket = DepartmentHandoffTicket
    allocation = HandoffStockAllocation
    return (select_current(allocation.lot_id).select_from(allocation).join(ticket, ticket.id == allocation.handoff_id)
        .where(allocation.lot_id.in_(lot_ids), (ticket.status == 'pending') | (
            (ticket.kind == 'sales') & (ticket.status == 'received'))))



def lot_balances(*, exclude_request_id=None, lot_ids=None):
    allocated_query = select_current(WarehouseAllocation.lot_id, func.sum(WarehouseAllocation.quantity).label('quantity'))
    ticket = DepartmentHandoffTicket
    allocation = HandoffStockAllocation
    usage_query = select_current(allocation.lot_id,
        func.sum(case((ticket.status == 'pending', allocation.quantity), else_=0)).label('reserved'),
        func.sum(case((ticket.status == 'received', allocation.quantity), else_=0)).label('sold')
        ).join(ticket, ticket.id == allocation.handoff_id).where(
            (ticket.status == 'pending') | ((ticket.kind == 'sales') & (ticket.status == 'received')))
    if exclude_request_id is not None:
        usage_query = usage_query.where(ticket.request_id != exclude_request_id)
    if lot_ids is not None:
        allocated_query = allocated_query.where(WarehouseAllocation.lot_id.in_(lot_ids))
        usage_query = usage_query.where(allocation.lot_id.in_(lot_ids))
    allocated = allocated_query.group_by(WarehouseAllocation.lot_id).subquery()
    usage = usage_query.group_by(allocation.lot_id).subquery()
    reserved = func.coalesce(usage.c.reserved, 0)
    statement = select_current(WarehouseLot.id.label('lot_id'), WarehouseLot.warehouse_order_id.label('order_id'), WarehouseLot.frozen_issue_id,
        WarehouseLot.product_id, WarehouseLot.material_key, WarehouseLot.stock_location, WarehouseLot.version,
        WarehouseLot.version_value, WarehouseLot.created_at.label('arrived_at'), reserved.label('reserved_quantity'),
        (WarehouseLot.quantity - func.coalesce(allocated.c.quantity, 0) - func.coalesce(usage.c.sold, 0) - reserved).label('available')
        ).select_from(WarehouseLot).outerjoin(allocated, allocated.c.lot_id == WarehouseLot.id).outerjoin(
            usage, usage.c.lot_id == WarehouseLot.id)
    if lot_ids is not None:
        statement = statement.where(WarehouseLot.id.in_(lot_ids))
    return statement.subquery()



def stock_distribution(lots, quantity):
    remaining = quantity
    allocated = []
    for lot, available in lots:
        taken = min(remaining, available)
        if taken > 0:
            allocated.append((lot, taken))
            remaining -= taken
        if remaining == 0:
            return allocated
    raise DomainError('warehouse_stock_insufficient', '可用库存不足，请刷新后重试', status_code=409)


def save_handoff_stock(session, document, allocated):
    session.add_all(HandoffStockAllocation(handoff_id=document.id, lot_id=lot.id,
        product_id=lot.product_id, customer_order_id=document.customer_order_id, quantity=quantity) for lot, quantity in allocated)


def lock_handoff_stock(session, document):
    allocation = HandoffStockAllocation
    rows = session.execute(select_current(WarehouseLot, allocation.quantity)
        .join(allocation, allocation.lot_id == WarehouseLot.id).where(allocation.handoff_id == document.id)
        .order_by(WarehouseLot.id).with_for_update(of=WarehouseLot)).all()
    if sum(quantity for _, quantity in rows) != document.quantity * document.source_units_per_item:
        raise DomainError('warehouse_stock_insufficient', '交接票预占库存已失效，请刷新后重试', status_code=409)
    return rows




def purchase_quantities(session, order_id, material_keys):
    if not material_keys:
        return {}
    purchase_lots = select_current(WarehouseLot.id).where(WarehouseLot.warehouse_order_id == order_id,
        WarehouseLot.purchase_receipt_id.is_not(None))
    balances = lot_balances(lot_ids=purchase_lots)
    capacity = balances.c.available
    return {key: int(quantity) for key, quantity in session.execute(select_current(balances.c.material_key,
        func.sum(capacity)).where(
        balances.c.material_key.in_(material_keys), balances.c.stock_location == 'transit',
        balances.c.frozen_issue_id.is_(None)).group_by(balances.c.material_key))}


def warehouse_dispatched(session, order_ids):
    if not order_ids:
        return {}
    return {order_id: int(quantity) for order_id, quantity in session.execute(
        select_current(WarehouseLot.warehouse_order_id, func.sum(WarehouseAllocation.quantity))
        .join(WarehouseAllocation, WarehouseAllocation.lot_id == WarehouseLot.id)
        .where(WarehouseLot.warehouse_order_id.in_(order_ids)).group_by(WarehouseLot.warehouse_order_id))}


def lock_available_lots(session, product_id, material_key, *, frozen_lot_id=None, exclude_request_id=None, purchase_work_order_id=None):
    eligible = WarehouseLot.frozen_issue_id.is_(None) if frozen_lot_id is None else WarehouseLot.id == frozen_lot_id
    if purchase_work_order_id is not None:
        eligible = eligible & (WarehouseLot.warehouse_order_id == purchase_work_order_id) & WarehouseLot.purchase_receipt_id.is_not(None)
    lots = list(session.scalars(select_current(WarehouseLot).where(WarehouseLot.product_id == product_id,
        WarehouseLot.material_key == material_key, WarehouseLot.stock_location == 'transit', eligible).order_by(WarehouseLot.id).with_for_update()))
    by_id = {lot.id: lot for lot in lots}
    balances = lot_balances(exclude_request_id=exclude_request_id)
    return [(by_id[lot_id], int(quantity)) for lot_id, quantity in session.execute(select_current(balances.c.lot_id,
        balances.c.available).where(balances.c.lot_id.in_(by_id), balances.c.available > 0).order_by(balances.c.lot_id)).all()]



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
