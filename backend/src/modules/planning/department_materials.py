"""Physical department holdings, with assembly components kept in their own units."""

from database import SessionLocal
from sqlalchemy import func, select

from modules.errors import DomainError
from modules.organization.read_api import department_names
from modules.planning.current_records import select_current
from modules.planning.material_tickets import repair_tickets, serialize_ticket
from modules.planning.persistence import (
    DepartmentWorkOrder,
    DepartmentWorkOrderMovement,
    OutsourceDispatch,
    OutsourceReturn,
    ProductionPlan,
    QcReworkEvent,
)
from modules.planning.snapshots import (
    handoff_contexts,
    item_key,
    material_labels,
    order_department_filter,
)
from modules.planning.work_orders import serialize_work_orders


def held_components(context, order, incoming, issued):
    required = context['requirements'][order.material_node_id]
    quantities = {part: -issued * units for part, units in required.items()}
    for material, quantity in incoming.items():
        for part, units in context['requirements'][material].items():
            if part not in quantities:
                raise DomainError('held_material_inconsistent', '在部物料组成与工单不一致', status_code=409)
            quantities[part] += int(quantity) * units
    return {part: quantity for part, quantity in quantities.items() if quantity > 0}


def repair_holdings(session, department_scope):
    tickets = repair_tickets().subquery()
    rows = session.execute(select_current(tickets, ProductionPlan.order_no, ProductionPlan.status).join(
        ProductionPlan, ProductionPlan.id == tickets.c.plan_id).where(
        tickets.c.target_code == department_scope, tickets.c.action == 'rework_return')
        .order_by(tickets.c.id.desc())).all()
    labels = material_labels(session, {row.material_order_id for row in rows})
    names = department_names(session)
    outstanding = {}
    if department_scope == 'outsource':
        returned = select_current(OutsourceReturn.dispatch_id,
            func.sum(OutsourceReturn.quantity).label('quantity')).group_by(OutsourceReturn.dispatch_id).subquery()
        outstanding = dict(session.execute(select_current(QcReworkEvent.ticket_id,
            func.sum(OutsourceDispatch.quantity - func.coalesce(returned.c.quantity, 0)))
            .select_from(OutsourceDispatch).join(QcReworkEvent, QcReworkEvent.id == OutsourceDispatch.rework_receipt_id)
            .outerjoin(returned, returned.c.dispatch_id == OutsourceDispatch.id)
            .where(QcReworkEvent.ticket_id.in_({row.id for row in rows}))
            .group_by(QcReworkEvent.ticket_id)).all())
    result = []
    for row in rows:
        pending = int(outstanding.get(row.id, 0))
        quantity = int(row.received_quantity) - pending
        if quantity > 0:
            result.append({'order': None, 'held_quantity': str(quantity), 'can_return': pending == 0,
                'repair': serialize_ticket(row, labels[row.material_order_id], names) | {
                    'receipt_id': None, 'outsource_available_quantity': None, 'outsource_pending_return': pending > 0}})
    return result


def list_department_materials(page, page_size, *, department_scope):
    if department_scope in {None, 'stamp', 'purchase', 'warehouse', 'finished', 'qc'}:
        raise DomainError('department_material_scope', '请使用所属生产部门的在部物料入口', status_code=403)
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        movement = DepartmentWorkOrderMovement
        received = select_current(movement.id).where(movement.work_order_id == DepartmentWorkOrder.id,
            movement.direction == 'receipt').correlate(DepartmentWorkOrder).exists()
        candidates = session.execute(select(DepartmentWorkOrder, ProductionPlan).join(ProductionPlan,
            ProductionPlan.id == DepartmentWorkOrder.production_plan_id).where(
            order_department_filter(department_scope), ProductionPlan.confirmed_at.is_not(None),
            ProductionPlan.status != 'draft', received).order_by(DepartmentWorkOrder.id.desc())).all()
        ids = {order.id for order, _ in candidates}
        incoming, issued = {}, {}
        for order_id, direction, material, quantity in session.execute(select_current(movement.work_order_id,
            movement.direction, movement.input_material_node_id, func.sum(movement.quantity))
            .where(movement.work_order_id.in_(ids))
            .group_by(movement.work_order_id, movement.direction, movement.input_material_node_id)):
            if direction == 'issue':
                issued[order_id] = issued.get(order_id, 0) + int(quantity)
            else:
                incoming.setdefault(order_id, {})[material] = int(quantity)
        if department_scope == 'outsource':
            returned = select_current(OutsourceReturn.dispatch_id,
                func.sum(OutsourceReturn.quantity).label('quantity')).group_by(OutsourceReturn.dispatch_id).subquery()
            for order_id, material, quantity in session.execute(select_current(movement.work_order_id,
                movement.input_material_node_id, func.sum(OutsourceDispatch.quantity - func.coalesce(returned.c.quantity, 0)))
                .select_from(OutsourceDispatch).join(movement, movement.id == OutsourceDispatch.receipt_id)
                .outerjoin(returned, returned.c.dispatch_id == OutsourceDispatch.id)
                .where(movement.work_order_id.in_(ids)).group_by(movement.work_order_id, movement.input_material_node_id)):
                receipts = incoming.setdefault(order_id, {})
                receipts[material] = receipts.get(material, 0) - int(quantity)
        contexts = handoff_contexts(session, {item_key(order) for order, _ in candidates})
        held = {}
        rows = []
        for order, plan in candidates:
            context = contexts[item_key(order)]
            components = held_components(context, order, incoming.get(order.id, {}), issued.get(order.id, 0))
            if not components:
                continue
            required = context['requirements'][order.material_node_id]
            if len(required) == 1:
                held[order.id] = str(next(iter(components.values())))
            else:
                kits = min(components.get(part, 0) // units for part, units in required.items())
                detail = '、'.join(f"{context['materials'][part]} {quantity}" for part, quantity in sorted(components.items()))
                held[order.id] = f'齐套 {kits} 套；{detail}'
            rows.append((order, plan))
        repairs = repair_holdings(session, department_scope)
        total = len(rows) + len(repairs)
        start = (page - 1) * page_size
        selected_repairs = repairs[start:start + page_size]
        offset = max(start - len(repairs), 0)
        selected = rows[offset:offset + page_size - len(selected_repairs)]
        serialized = serialize_work_orders(session, selected, include_components=False)
        return [*selected_repairs, *[{'order': order, 'held_quantity': held[order['id']]} for order in serialized]], total
