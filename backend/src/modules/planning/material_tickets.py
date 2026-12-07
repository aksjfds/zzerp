"""One scoped, paged inbox for normal, repair and QC return tickets."""

from database import SessionLocal
from domain.production_operations import allows_department_filter, selected_operations
from domain.time import BUSINESS_TIMEZONE
from sqlalchemy import BigInteger, case, func, literal, or_, select, union_all
from sqlalchemy.orm import aliased

from modules.errors import DomainError
from modules.organization.read_api import RECEIPT_DISABLED_CODES, operation_names
from modules.planning.current_records import select_current
from modules.planning.handoff_access import handoff_side_filter
from modules.planning.handoff_lifecycle import handoff_number
from modules.planning.handoff_reservations import pending_rework_returns
from modules.planning.persistence import (
    DepartmentHandoffTicket,
    DepartmentWorkOrder,
    DepartmentWorkOrderMovement,
    OutsourceDispatch,
    OutsourceReturn,
    PlanProductRoute,
    ProductionPlan,
    ProductionPlanItem,
    QcInspection,
    QcReceipt,
    QcRepairCase,
    QcReworkEvent,
    WarehouseLot,
    WarehousePick,
)
from modules.planning.plan_design import (
    handoff_contexts,
    item_key,
    material_number,
    material_order_profiles,
)


def route_condition(route, order):
    return ((route.production_plan_id == order.production_plan_id)
            & (route.plan_item_id == order.plan_item_id)
            & (route.material_node_id == order.material_node_id)
            & (route.department_node_id == order.department_node_id))


def normal_tickets():
    source, target = aliased(DepartmentWorkOrder), aliased(DepartmentWorkOrder)
    source_route, target_route = aliased(PlanProductRoute), aliased(PlanProductRoute)
    receipt = aliased(DepartmentWorkOrderMovement)
    received = select_current(receipt.id).where(receipt.ticket_id == DepartmentHandoffTicket.id).exists()
    received_quantity = select_current(func.coalesce(func.sum(receipt.quantity), 0)).where(
        receipt.ticket_id == DepartmentHandoffTicket.id).scalar_subquery()
    inspected = select_current(QcInspection.id).where(QcInspection.source_ticket_id == DepartmentHandoffTicket.id).exists()
    action = case(((target_route.department_code == 'qc') & (DepartmentHandoffTicket.status == 'received'), 'none'), (received & (target_route.department_code == 'outsource'), 'outsource'),
                  (received | inspected, 'none'), (target_route.department_code == 'qc', 'qc_receive'),
                  (target_route.department_code.in_(RECEIPT_DISABLED_CODES), 'none'), else_='receive')
    return (select_current(literal('normal').label('kind'), DepartmentHandoffTicket.id.label('id'),
        source.id.label('material_order_id'), target.id.label('target_order_id'), target.production_plan_id.label('plan_id'),
        source_route.department_code.label('source_code'), target_route.department_code.label('target_code'),
        DepartmentHandoffTicket.quantity.label('quantity'), DepartmentHandoffTicket.created_at.label('created_at'),
        DepartmentWorkOrderMovement.note.label('note'), action.label('action'),
        case((target_route.department_code == 'qc', select_current(func.coalesce(func.sum(QcReceipt.quantity), 0)).where(QcReceipt.handoff_id == DepartmentHandoffTicket.id).scalar_subquery()), else_=received_quantity).label('received_quantity'),
        DepartmentWorkOrderMovement.document_type.label('document_type'), DepartmentWorkOrderMovement.worker_name.label('worker_name'), DepartmentWorkOrderMovement.piecework_process.label('piecework_process'), DepartmentHandoffTicket.id.label('handoff_id'), DepartmentHandoffTicket.status.label('handoff_status'), DepartmentHandoffTicket.revision.label('handoff_revision'), DepartmentHandoffTicket.department_code.label('handoff_department'), literal(None, type_=BigInteger).label('original_worker_id'))
        .select_from(DepartmentHandoffTicket)
        .join(DepartmentWorkOrderMovement, DepartmentWorkOrderMovement.id == DepartmentHandoffTicket.issue_movement_id)
        .join(source, source.id == DepartmentWorkOrderMovement.work_order_id)
        .join(target, target.id == DepartmentHandoffTicket.target_work_order_id)
        .join(source_route, route_condition(source_route, source)).join(target_route, route_condition(target_route, target)))


def repair_tickets():
    received_quantity = select_current(QcReworkEvent.quantity).where(QcReworkEvent.ticket_id == QcRepairCase.id,
        QcReworkEvent.action == 'receive').scalar_subquery()
    received = select_current(QcReworkEvent.id).where(QcReworkEvent.ticket_id == QcRepairCase.id,
                                             QcReworkEvent.action == 'receive').exists()
    returned = select_current(QcReworkEvent.id).where(QcReworkEvent.ticket_id == QcRepairCase.id,
                                             QcReworkEvent.action == 'return').exists()
    return (select_current(literal('rework').label('kind'), QcRepairCase.id.label('id'),
        QcInspection.work_order_id.label('material_order_id'), literal(None, type_=BigInteger).label('target_order_id'),
        DepartmentWorkOrder.production_plan_id.label('plan_id'), literal('qc').label('source_code'),
        DepartmentHandoffTicket.target_department_code.label('target_code'),
        DepartmentHandoffTicket.quantity.label('quantity'),
        DepartmentHandoffTicket.created_at.label('created_at'),
        QcInspection.note.label('note'),
        case(((DepartmentHandoffTicket.payload['completion_transfer'].as_boolean().is_(True)) & (DepartmentHandoffTicket.status == 'confirmed'), 'cleanup_receive'), ((DepartmentHandoffTicket.payload['completion_transfer'].as_boolean().is_(True)) & (DepartmentHandoffTicket.status == 'received'), 'none'), (returned, 'none'), (received, 'rework_return'), else_='rework_receive').label('action'),
        func.coalesce(received_quantity, 0).label('received_quantity'), literal('normal').label('document_type'), QcInspection.repair_worker_name.label('worker_name'), literal('').label('piecework_process'), DepartmentHandoffTicket.id.label('handoff_id'), DepartmentHandoffTicket.status.label('handoff_status'), DepartmentHandoffTicket.revision.label('handoff_revision'), DepartmentHandoffTicket.department_code.label('handoff_department'), QcInspection.repair_worker_id.label('original_worker_id'))
        .select_from(QcRepairCase).join(DepartmentHandoffTicket, DepartmentHandoffTicket.repair_case_id == QcRepairCase.id).join(QcInspection, QcInspection.id == QcRepairCase.inspection_id)
        .join(DepartmentWorkOrder, DepartmentWorkOrder.id == QcInspection.work_order_id))


def return_tickets():
    return (select_current(literal('return').label('kind'), QcReworkEvent.id.label('id'),
        QcInspection.work_order_id.label('material_order_id'), QcInspection.work_order_id.label('target_order_id'),
        DepartmentWorkOrder.production_plan_id.label('plan_id'), QcInspection.repair_department_code.label('source_code'),
        DepartmentHandoffTicket.target_department_code.label('target_code'), QcReworkEvent.quantity.label('quantity'),
        DepartmentHandoffTicket.created_at.label('created_at'), QcReworkEvent.note.label('note'),
        case((DepartmentHandoffTicket.status == 'received', 'none'), (DepartmentHandoffTicket.payload['completion_transfer'].as_boolean().is_(True), 'cleanup_receive'), else_='qc_receive').label('action'),
        select_current(func.coalesce(func.sum(QcReceipt.quantity), 0)).where(QcReceipt.handoff_id == DepartmentHandoffTicket.id).scalar_subquery().label('received_quantity'), literal('normal').label('document_type'), QcReworkEvent.worker_name.label('worker_name'), literal('').label('piecework_process'), DepartmentHandoffTicket.id.label('handoff_id'), DepartmentHandoffTicket.status.label('handoff_status'), DepartmentHandoffTicket.revision.label('handoff_revision'), DepartmentHandoffTicket.department_code.label('handoff_department'), literal(None, type_=BigInteger).label('original_worker_id'))
        .select_from(QcReworkEvent).join(DepartmentHandoffTicket, DepartmentHandoffTicket.rework_event_id == QcReworkEvent.id).join(QcRepairCase, QcRepairCase.id == QcReworkEvent.ticket_id)
        .join(QcInspection, QcInspection.id == QcRepairCase.inspection_id)
        .join(DepartmentWorkOrder, DepartmentWorkOrder.id == QcInspection.work_order_id)
        .where(QcReworkEvent.action == 'return'))



def warehouse_tickets():
    inspected = select_current(QcInspection.id).where(QcInspection.source_pick_id == WarehousePick.id).exists()
    receipt = aliased(DepartmentWorkOrderMovement)
    received_quantity = select_current(func.coalesce(func.sum(receipt.quantity), 0)).where(receipt.warehouse_pick_id == WarehousePick.id).scalar_subquery()
    received = select_current(receipt.id).where(receipt.warehouse_pick_id == WarehousePick.id).exists()
    action = case(((PlanProductRoute.department_code == 'qc') & (DepartmentHandoffTicket.status == 'received'), 'none'), (received & (PlanProductRoute.department_code == 'outsource'), 'outsource'),
                  (received | inspected, 'none'), (PlanProductRoute.department_code == 'qc', 'qc_receive'), else_='receive')
    return (select_current(literal('warehouse').label('kind'), WarehousePick.id.label('id'),
        WarehousePick.route_warehouse_order_id.label('material_order_id'), WarehousePick.target_order_id.label('target_order_id'),
        DepartmentWorkOrder.production_plan_id.label('plan_id'), DepartmentHandoffTicket.department_code.label('source_code'),
        PlanProductRoute.department_code.label('target_code'), WarehousePick.handoff_quantity.label('quantity'),
        DepartmentHandoffTicket.created_at.label('created_at'), WarehousePick.note.label('note'),
        action.label('action'),
        case((PlanProductRoute.department_code == 'qc', select_current(func.coalesce(func.sum(QcReceipt.quantity), 0)).where(QcReceipt.handoff_id == DepartmentHandoffTicket.id).scalar_subquery()), else_=received_quantity).label('received_quantity'), literal('normal').label('document_type'), literal('').label('worker_name'), literal('').label('piecework_process'), DepartmentHandoffTicket.id.label('handoff_id'), DepartmentHandoffTicket.status.label('handoff_status'), DepartmentHandoffTicket.revision.label('handoff_revision'), DepartmentHandoffTicket.department_code.label('handoff_department'), literal(None, type_=BigInteger).label('original_worker_id'))
        .select_from(WarehousePick).join(DepartmentHandoffTicket, DepartmentHandoffTicket.warehouse_pick_id == WarehousePick.id).join(DepartmentWorkOrder, DepartmentWorkOrder.id == WarehousePick.target_order_id)
        .join(PlanProductRoute, route_condition(PlanProductRoute, DepartmentWorkOrder)))


def auxiliary_outgoing_tickets():
    movement = DepartmentWorkOrderMovement
    kind = case((movement.output_material_node_id.is_not(None), 'component'), (movement.freeze_to_warehouse.is_(True), 'frozen'),
        (movement.quality_status == 'scrap', 'scrap'), else_='terminal')
    received = select_current(func.coalesce(func.sum(WarehouseLot.quantity), 0)).where(or_(
        WarehouseLot.frozen_issue_id == movement.id, WarehouseLot.scrap_issue_id == movement.id)
        ).correlate(movement).scalar_subquery()
    return (select_current(kind.label('kind'), movement.id.label('id'),
        DepartmentWorkOrder.id.label('material_order_id'), literal(None, type_=BigInteger).label('target_order_id'),
        DepartmentWorkOrder.production_plan_id.label('plan_id'), PlanProductRoute.department_code.label('source_code'),
        DepartmentHandoffTicket.target_department_code.label('target_code'), movement.quantity.label('quantity'), DepartmentHandoffTicket.created_at.label('created_at'),
        movement.note.label('note'), case((movement.freeze_to_warehouse.is_(True) & (DepartmentHandoffTicket.status == 'confirmed'), 'frozen_receive'), else_='none').label('action'), received.label('received_quantity'),
        movement.document_type.label('document_type'), movement.worker_name.label('worker_name'),
        movement.piecework_process.label('piecework_process'), DepartmentHandoffTicket.id.label('handoff_id'), DepartmentHandoffTicket.status.label('handoff_status'), DepartmentHandoffTicket.revision.label('handoff_revision'), DepartmentHandoffTicket.department_code.label('handoff_department'), literal(None, type_=BigInteger).label('original_worker_id')).select_from(movement).join(DepartmentHandoffTicket, DepartmentHandoffTicket.issue_movement_id == movement.id).join(DepartmentWorkOrder,
            DepartmentWorkOrder.id == movement.work_order_id).join(PlanProductRoute, route_condition(PlanProductRoute, DepartmentWorkOrder))
        .where(movement.direction == 'issue', DepartmentHandoffTicket.target_work_order_id.is_(None)))

def pending_incoming_condition(tickets):
    return (tickets.c.action.not_in(('none', 'outsource'))
        & ~(tickets.c.target_code.in_(('grinding', 'outsource')) & (tickets.c.action == 'rework_return')))


def handoff_statement(*, department_scope, unreceived=False, processed=False, plan_no=None, target_order_id=None, department_code=None, direction='incoming'):
    if not allows_department_filter(department_scope, department_code):
        raise DomainError('handoff_department_denied', '只能查看本部门的交接票', status_code=403)
    scope = department_code or department_scope
    queries = [normal_tickets(), repair_tickets(), return_tickets(), warehouse_tickets()]
    queries.append(auxiliary_outgoing_tickets())
    tickets = union_all(*queries).subquery()
    statement = select_current(tickets, ProductionPlan.plan_no, ProductionPlan.status).join(
        ProductionPlan, ProductionPlan.id == tickets.c.plan_id)
    if scope is not None:
        department = tickets.c.source_code if direction == 'outgoing' else tickets.c.target_code
        operations = selected_operations(scope)
        if scope == 'warehouse' and direction == 'outgoing':
            operations = tuple(code for code in operations if code != 'finished')
        statement = statement.where(department.in_(operations))
    visible = handoff_side_filter(department_scope, incoming=direction != 'outgoing')
    if visible is not True:
        statement = statement.where(tickets.c.handoff_id.in_(select(DepartmentHandoffTicket.id).where(visible)))
    if plan_no:
        statement = statement.where(ProductionPlan.plan_no.ilike(f'%{plan_no.strip()}%'))
    if target_order_id is not None:
        statement = statement.where(tickets.c.target_order_id == target_order_id)
    if unreceived or (processed and direction == 'incoming'):
        pending = pending_incoming_condition(tickets)
        if direction == 'outgoing':
            pending = (pending | (tickets.c.received_quantity < tickets.c.quantity)) & (tickets.c.kind != 'terminal')
        statement = statement.where(~pending if processed else pending)
    return statement


def list_handoff_tickets(page, page_size, *, department_scope, unreceived=False, processed=False, plan_no=None, target_order_id=None, department_code=None, direction='incoming'):
    statement = handoff_statement(department_scope=department_scope, unreceived=unreceived,
        processed=processed, plan_no=plan_no, target_order_id=target_order_id, department_code=department_code, direction=direction)
    with SessionLocal() as session:
        total = session.scalar(select_current(func.count()).select_from(statement.subquery())) or 0
        rows = session.execute(statement.order_by(statement.selected_columns.created_at.desc(), statement.selected_columns.kind, statement.selected_columns.id.desc())
                               .offset((page - 1) * page_size).limit(page_size)).all()
        return serialize_tickets(session, rows), total


def serialize_tickets(session, rows):
    if not rows:
        return []
    profiles = material_order_profiles(session, {row.material_order_id for row in rows}
        | {row.target_order_id for row in rows if row.target_order_id is not None})
    labels = {order_id: profile[0] for order_id, profile in profiles.items()}
    names = operation_names(session)
    frozen_orders = set(session.scalars(select(DepartmentWorkOrder.id).join(ProductionPlanItem,
        (ProductionPlanItem.production_plan_id == DepartmentWorkOrder.production_plan_id)
        & (ProductionPlanItem.plan_item_id == DepartmentWorkOrder.plan_item_id)).where(
        DepartmentWorkOrder.id.in_({row.material_order_id for row in rows}), ProductionPlanItem.freeze_note.is_not(None))))
    component_issues = list(session.scalars(select_current(DepartmentWorkOrderMovement).where(
        DepartmentWorkOrderMovement.id.in_({row.id for row in rows if row.kind == 'component'}))))
    component_orders = {order.id: order for order in session.scalars(select(DepartmentWorkOrder).where(
        DepartmentWorkOrder.id.in_({issue.work_order_id for issue in component_issues})))}
    contexts = handoff_contexts(session, {item_key(order) for order in component_orders.values()})
    component_labels = {}
    for issue in component_issues:
        order = component_orders[issue.work_order_id]
        context = contexts[item_key(order)]
        component_labels[issue.id] = labels[order.id] | {
            'material_no': material_number(context, issue.output_material_node_id),
            'material_name': context['materials'][issue.output_material_node_id]}
    receipts = list(session.scalars(select_current(DepartmentWorkOrderMovement).where(
        DepartmentWorkOrderMovement.direction == 'receipt', or_(
            DepartmentWorkOrderMovement.ticket_id.in_({row.id for row in rows if row.kind == 'normal'}),
            DepartmentWorkOrderMovement.warehouse_pick_id.in_({row.id for row in rows if row.kind == 'warehouse'})))))
    receipt_ids = {('normal', row.ticket_id) if row.ticket_id is not None else ('warehouse', row.warehouse_pick_id): row.id
                   for row in receipts}
    processing = outsource_ticket_status(session, receipts)
    reserved_returns = pending_rework_returns(session, {row.id for row in rows if row.action == 'rework_return'})
    return [serialize_ticket(row, component_labels[row.id] if row.kind == 'component' else labels[row.material_order_id], names) | {
        **({'source_department': profiles[row.material_order_id][1]} if row.kind not in {'warehouse', 'return'} else {}),
        **({'target_department': profiles[row.target_order_id][1]} if row.target_order_id is not None else {}),
        'action': 'none' if row.action == 'rework_return' and row.id in reserved_returns else row.action,
        'frozen_product': row.material_order_id in frozen_orders,
        'receipt_id': receipt_ids.get((row.kind, row.id)),
        'outsource_available_quantity': processing.get(receipt_ids.get((row.kind, row.id)), (None, False))[0] if row.action == 'outsource' else None,
        'outsource_pending_return': processing.get(receipt_ids.get((row.kind, row.id)), (None, False))[1] if row.action == 'outsource' else False,
    } for row in rows]



def outsource_ticket_status(session, receipts):
    if not receipts:
        return {}
    dispatch_ids = select_current(OutsourceDispatch.id).where(OutsourceDispatch.receipt_id.in_({row.id for row in receipts}))
    returned = select_current(OutsourceReturn.dispatch_id, func.sum(OutsourceReturn.quantity).label('quantity'))\
        .where(OutsourceReturn.dispatch_id.in_(dispatch_ids)).group_by(OutsourceReturn.dispatch_id).subquery()
    batches = session.execute(select_current(OutsourceDispatch.receipt_id, OutsourceDispatch.quantity,
        func.coalesce(returned.c.quantity, 0)).outerjoin(returned, returned.c.dispatch_id == OutsourceDispatch.id)
        .where(OutsourceDispatch.receipt_id.in_({row.id for row in receipts}))).all()
    dispatched, pending = {}, set()
    for receipt_id, quantity, received in batches:
        dispatched[receipt_id] = dispatched.get(receipt_id, 0) + quantity
        if quantity > received:
            pending.add(receipt_id)
    return {row.id: (str(row.quantity - dispatched.get(row.id, 0)), row.id in pending) for row in receipts}


def serialize_ticket(row, material, names):
    finished = row.target_code == 'finished'
    if finished:
        material = material | {'material_no': material['factory_code'], 'material_name': '成品'}
    return {'is_finished': finished, 'document_type': row.document_type, 'worker_name': row.worker_name, 'original_worker_id': row.original_worker_id, 'piecework_process': row.piecework_process, 'id': row.handoff_id, 'source_record_id': row.id, 'revision': row.handoff_revision, 'status': row.handoff_status, 'department_code': row.handoff_department, 'kind': row.kind, 'action': row.action, 'ticket_no': handoff_number(row.handoff_id),
        **material, 'plan_no': row.plan_no, 'plan_status': row.status,
        'source_department': names[row.handoff_department], 'target_operation_code': row.target_code,
        'target_department': {'component': '半成品仓', 'frozen': '半成品仓', 'scrap': '报废仓', 'terminal': '终端出料'}.get(row.kind, names.get(row.target_code, '终端出料')),
        'can_receive': row.action == 'receive', 'quantity': row.quantity,
        'received_quantity': str(int(row.received_quantity)),
        'target_work_order_id': row.target_order_id,
        'created_at': row.created_at.astimezone(BUSINESS_TIMEZONE).strftime('%Y-%m-%d %H:%M:%S'), 'note': row.note}
