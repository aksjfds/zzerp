"""Physical department holdings, with assembly components kept in their own units."""

from query_filters import search_term
from sqlalchemy import func, select

from database import SessionLocal
from domain.production_operations import selected_operations
from modules.errors import DomainError
from modules.organization.read_api import operation_names
from modules.planning.handoff_access import handoff_side_filter
from modules.planning.current_records import select_current
from modules.planning.handoff_reservations import (
    pending_movements,
    pending_rework_returns,
)
from modules.planning.issue_limits import components_after_pending
from modules.planning.material_balances import held_components
from modules.planning.material_search import matching_material_orders
from modules.planning.material_tickets import repair_tickets, serialize_ticket
from modules.planning.outsourcing_queries import dispatch_details, serialize_receipts
from modules.planning.persistence import (
    DepartmentHandoffTicket,
    DepartmentWorkOrder,
    DepartmentWorkOrderMovement,
    OutsourceDispatch,
    OutsourceReturn,
    ProductionPlan,
    ProductionPlanItem,
    QcReworkEvent,
)
from modules.planning.plan_design import (
    handoff_contexts,
    item_key,
    material_labels,
    order_scope_filter,
)
from modules.planning.work_orders import serialize_work_orders


def repair_holdings(session, department_scope, keyword="", plan_no="", *, search=""):
    tickets = repair_tickets().subquery()
    rows = session.execute(select_current(tickets, ProductionPlan.plan_no, ProductionPlan.status, ProductionPlanItem.freeze_note)
        .select_from(tickets).join(ProductionPlan, ProductionPlan.id == tickets.c.plan_id)
        .join(DepartmentWorkOrder, DepartmentWorkOrder.id == tickets.c.material_order_id)
        .join(ProductionPlanItem, (ProductionPlanItem.production_plan_id == DepartmentWorkOrder.production_plan_id)
              & (ProductionPlanItem.plan_item_id == DepartmentWorkOrder.plan_item_id)).where(
        tickets.c.target_code.in_(selected_operations(department_scope)),
        tickets.c.handoff_id.in_(select(DepartmentHandoffTicket.id).where(handoff_side_filter(department_scope, incoming=True))), tickets.c.action == 'rework_return',
        tickets.c.material_order_id.in_(matching_material_orders(keyword, plan_no, search=search)) if keyword.strip() or plan_no.strip() or search else True)
        .order_by(tickets.c.id.desc())).all()
    labels = material_labels(session, {row.material_order_id for row in rows})
    names = operation_names(session)
    reserved_returns = pending_rework_returns(session, {row.id for row in rows})
    outstanding = {}
    if department_scope == 'outsource':
        returned = select_current(OutsourceReturn.dispatch_id,
            func.sum(OutsourceReturn.quantity).label('quantity')).group_by(OutsourceReturn.dispatch_id).subquery()
        outstanding = {ticket_id: (int(sent), int(completed)) for ticket_id, sent, completed in session.execute(select_current(QcReworkEvent.ticket_id,
            func.sum(OutsourceDispatch.quantity), func.sum(func.coalesce(returned.c.quantity, 0)))
            .select_from(OutsourceDispatch).join(QcReworkEvent, QcReworkEvent.id == OutsourceDispatch.rework_receipt_id)
            .outerjoin(returned, returned.c.dispatch_id == OutsourceDispatch.id)
            .where(QcReworkEvent.ticket_id.in_({row.id for row in rows}))
            .group_by(QcReworkEvent.ticket_id)).all()}
    result = []
    for row in rows:
        sent, completed = outstanding.get(row.id, (0, 0))
        pending = sent - completed
        quantity = int(row.received_quantity) - pending
        if quantity > 0 or pending > 0:
            ready = department_scope != 'outsource' or (sent == completed if row.status == 'completed' or row.freeze_note is not None else sent == completed == int(row.received_quantity))
            can_return = ready and row.id not in reserved_returns
            result.append({'order': None, 'held_quantity': str(quantity), 'can_return': can_return,
                'can_outsource': department_scope == 'outsource' and row.freeze_note is None and sent < int(row.received_quantity),
                'repair': serialize_ticket(row, labels[row.material_order_id], names) | {
                    'frozen_product': row.freeze_note is not None, 'receipt_id': None, 'outsource_available_quantity': None, 'outsource_pending_return': pending > 0}})
    return result


def list_department_materials(page, page_size, *, department_scope, include_outsourcing, keyword="", plan_no="", table_filters=None):
    if department_scope in {None, 'stamp', 'purchase', 'warehouse', 'finished', 'qc'}:
        raise DomainError('department_material_scope', '请使用所属生产部门的在部物料入口', status_code=403)
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        movement = DepartmentWorkOrderMovement
        received = select_current(movement.id).where(movement.work_order_id == DepartmentWorkOrder.id,
            movement.direction == 'receipt').correlate(DepartmentWorkOrder).exists()
        candidates = session.execute(select(DepartmentWorkOrder, ProductionPlan).join(ProductionPlan,
            ProductionPlan.id == DepartmentWorkOrder.production_plan_id).where(
            order_scope_filter(department_scope), ProductionPlan.confirmed_at.is_not(None),
            ProductionPlan.status != 'draft', received,
            DepartmentWorkOrder.id.in_(matching_material_orders(keyword, plan_no, search=search_term(table_filters))) if keyword.strip() or plan_no.strip() or search_term(table_filters) else True).order_by(DepartmentWorkOrder.id.desc())).all()
        ids = {order.id for order, _ in candidates}
        incoming, issued, issued_parts = {}, {}, {}
        for order_id, direction, material, output, quantity in session.execute(select_current(movement.work_order_id,
            movement.direction, movement.input_material_node_id, movement.output_material_node_id, func.sum(movement.quantity))
            .where(movement.work_order_id.in_(ids))
            .group_by(movement.work_order_id, movement.direction, movement.input_material_node_id, movement.output_material_node_id)):
            if output is not None:
                issued_parts.setdefault(order_id, {})[output] = int(quantity)
            elif direction == 'issue':
                issued[order_id] = issued.get(order_id, 0) + int(quantity)
            else:
                incoming.setdefault(order_id, {})[material] = int(quantity)
        external = {}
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
                external[order_id] = external.get(order_id, 0) + int(quantity)
        contexts = handoff_contexts(session, {item_key(order) for order, _ in candidates})
        held = {}
        component_balances = {}
        rows = []
        for order, plan in candidates:
            context = contexts[item_key(order)]
            components = held_components(context, order, incoming.get(order.id, {}), issued.get(order.id, 0), issued_parts.get(order.id, {}))
            if not components and external.get(order.id, 0) <= 0:
                continue
            required = context['requirements'][order.material_node_id]
            component_balances[order.id] = components
            if len(required) == 1:
                held[order.id] = str(next(iter(components.values()), 0))
            else:
                kits = min(components.get(part, 0) // units for part, units in required.items())
                if department_scope in {'assembly', 'laser'}:
                    held[order.id] = str(kits)
                else:
                    detail = '、'.join(f"{context['materials'][part]} {quantity}" for part, quantity in sorted(components.items()))
                    held[order.id] = f'齐套 {kits} 套；{detail}'
            rows.append((order, plan))
        repairs = repair_holdings(session, department_scope, keyword, plan_no, search=search_term(table_filters))
        total = len(rows) + len(repairs)
        start = (page - 1) * page_size
        selected_repairs = repairs[start:start + page_size]
        offset = max(start - len(repairs), 0)
        selected = rows[offset:offset + page_size - len(selected_repairs)]
        serialized = serialize_work_orders(session, selected, include_components=department_scope in {'assembly', 'laser'},
            department_scope=department_scope,
            contexts={item_key(order): contexts[item_key(order)] for order, _ in selected})
        transfers = {}
        if department_scope in {'assembly', 'laser'} and selected:
            pending_by_order = {}
            for document in pending_movements(session, {order.id for order, _ in selected}):
                pending_by_order.setdefault(document.work_order_id, []).append(document)
            transfers = {order.id: components_after_pending(
                contexts[item_key(order)], order, incoming.get(order.id, {}), issued.get(order.id, 0),
                issued_parts.get(order.id, {}), pending_by_order.get(order.id, ())) for order, _ in selected}
        result = [*selected_repairs, *[{'order': order, 'held_quantity': held[order['id']],
            'can_transfer_components': order['plan_status'] == 'completed' or order['is_frozen'],
            'can_outsource': department_scope == 'outsource' and not order['is_frozen'],
            'components': [component | {'held_quantity': str(component_balances[order['id']].get(component['material_node_id'], 0)), 'transfer_quantity': str(max(transfers.get(order['id'], {}).get(component['material_node_id'], 0), 0))}
                           for component in order['components']]} for order in serialized]]
        if department_scope == 'outsource' and include_outsourcing:
            attach_outsourcing(session, result)
        return result, total


def attach_outsourcing(session, rows):
    order_ids = {row['order']['id'] for row in rows if row['order'] is not None}
    receipts = list(session.scalars(select_current(DepartmentWorkOrderMovement).where(
        DepartmentWorkOrderMovement.work_order_id.in_(order_ids), DepartmentWorkOrderMovement.direction == 'receipt')
        .order_by(DepartmentWorkOrderMovement.id)))
    by_order = {}
    for record, data in zip(receipts, serialize_receipts(session, receipts), strict=True):
        by_order.setdefault(record.work_order_id, []).append(data)
    case_ids = {row['repair']['source_record_id'] for row in rows if row.get('repair')}
    rework_receipts = list(session.scalars(select_current(QcReworkEvent).where(
        QcReworkEvent.ticket_id.in_(case_ids), QcReworkEvent.action == 'receive')))
    _, batches = dispatch_details(session, rework_receipt_ids={receipt.id for receipt in rework_receipts})
    by_case = {receipt.ticket_id: batches.get(receipt.id, []) for receipt in rework_receipts}
    for row in rows:
        if row['order'] is not None:
            row['outsource_receipts'] = by_order.get(row['order']['id'], [])
            row['outsource_dispatches'] = [batch for receipt in row['outsource_receipts'] for batch in receipt['dispatches']]
        else:
            row['outsource_receipts'] = []
            row['outsource_dispatches'] = by_case.get(row['repair']['source_record_id'], [])
