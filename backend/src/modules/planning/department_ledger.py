"""Unified material-operation ledger including original and withdrawal evidence."""

from domain.production_scope import execution_scope, workshop_scope
from domain.outsourcing import OUTSOURCE_PROCESS_NAMES
from domain.time import BUSINESS_TIMEZONE
from domain.warehouse import STOCK_LOCATIONS
from query_filters import search_term, time_ordering
from sqlalchemy import case, func, literal, or_, select, tuple_, union_all

from database import SessionLocal
from domain.production_operations import allows_department_filter, selected_operations
from modules.errors import DomainError
from modules.identity.read_api import usernames_by_ids
from modules.organization.read_api import operation_names
from modules.planning.current_records import OPERATION_MODELS
from modules.planning.material_movements import serialize_movements
from modules.planning.material_search import filter_dates, matching_material_orders
from modules.planning.persistence import (
    DepartmentHandoffTicket,
    DepartmentWorkOrder,
    DepartmentWorkOrderMovement,
    WorkshopAssignment,
    HandoffStockAllocation,
    OutsourceDispatch,
    OutsourceReturn,
    PurchaseOrder,
    PurchaseReceipt,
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
    order_department_filter,
    order_scope_filter,
    order_target_filter,
    plan_items,
    plan_material_context,
    route_key,
    route_references,
    task_operation_label,
)
from modules.planning.quality_queries import order_labels
from modules.planning.revocations import (
    ledger_revocation_blockers,
    manual_stock_blocker,
    revocation_blocker,
)
from modules.planning.sales_dispatch import (
    matching_shipment_items,
    sales_shipment_index,
    serialize_sales_shipments,
)
from modules.planning.work_order_access import load_scoped_order


def operation_columns(kind, model, order_id, label, quantity, input_material=None):
    return [literal(kind).label('kind'), model.id.label('id'), order_id.label('order_id'),
        label.label('label'), quantity.label('quantity'), model.actor_user_id.label('actor_id'),
        model.created_at.label('created_at'), model.note.label('note'), model.revoked_at.label('revoked_at'),
        model.revoked_by.label('revoked_by'), model.revoke_reason.label('revoke_reason'),
        (input_material if input_material is not None else literal(None)).label('input_material')]


def history_queries(scope, authorization_scope):
    targets, shops = execution_scope(authorization_scope), workshop_scope(authorization_scope)
    assignment_shop = WorkshopAssignment.workshop_code.in_(shops) if shops is not None else True
    movement_shop = or_(DepartmentWorkOrderMovement.assignment_id.is_(None),
        DepartmentWorkOrderMovement.assignment_id.in_(select(WorkshopAssignment.id).where(assignment_shop))) if shops is not None else True
    movement = select(*operation_columns('movement', DepartmentWorkOrderMovement,
        DepartmentWorkOrderMovement.work_order_id, DepartmentWorkOrderMovement.direction,
        DepartmentWorkOrderMovement.quantity, DepartmentWorkOrderMovement.input_material_node_id)).select_from(DepartmentWorkOrderMovement).join(DepartmentWorkOrder,
        DepartmentWorkOrder.id == DepartmentWorkOrderMovement.work_order_id)
    if scope is not None:
        condition = order_scope_filter(scope, authorization_scope=authorization_scope)
        if scope == 'warehouse' and (targets is None or 'warehouse' in targets):
            condition = condition | (
                order_department_filter('qc') & (DepartmentWorkOrderMovement.quality_status == 'scrap'))
        movement = movement.where(condition, movement_shop)
    queries = [movement]
    if scope is None or {'stamp', 'cnc', 'grinding', 'vibration'}.intersection(selected_operations(scope)):
        queries.append(select(*operation_columns('assignment', WorkshopAssignment, WorkshopAssignment.work_order_id,
            literal('派工'), WorkshopAssignment.quantity)).join(DepartmentWorkOrder, DepartmentWorkOrder.id == WorkshopAssignment.work_order_id)
                  .where(WorkshopAssignment.qc_receipt_id.is_(None),
                   order_scope_filter(scope, authorization_scope=authorization_scope) if scope is not None else True, assignment_shop))
    if scope in {None, 'qc'}:
        queries.append(select(*operation_columns('qc_receipt', QcReceipt, QcReceipt.work_order_id, literal('QC到料'), QcReceipt.quantity)).where(order_target_filter(QcReceipt.work_order_id, authorization_scope)))
        queries.append(select(*operation_columns('qc_assignment', WorkshopAssignment, WorkshopAssignment.work_order_id, literal('QC派工'), WorkshopAssignment.quantity)).where(WorkshopAssignment.qc_receipt_id.is_not(None),
            order_target_filter(WorkshopAssignment.work_order_id, authorization_scope), assignment_shop))
        queries.append(select(*operation_columns('inspection', QcInspection, QcInspection.work_order_id,
            literal('质检'), QcInspection.good_quantity + QcInspection.scrap_quantity + QcInspection.rework_quantity + QcInspection.lost_quantity)).where(
            order_target_filter(QcInspection.work_order_id, authorization_scope),
            QcInspection.assignment_id.in_(select(WorkshopAssignment.id).where(assignment_shop)) if shops is not None else True))
    repair = select(*operation_columns('rework', QcReworkEvent, QcInspection.work_order_id,
        QcReworkEvent.action, QcReworkEvent.quantity)).select_from(QcReworkEvent).join(QcRepairCase,
        QcRepairCase.id == QcReworkEvent.ticket_id).join(QcInspection, QcInspection.id == QcRepairCase.inspection_id)
    if scope is not None:
        repair = repair.where(QcInspection.repair_department_code.in_(selected_operations(scope)))
    if targets is not None:
        repair = repair.where(QcInspection.repair_department_code.in_(targets))
    queries.append(repair)
    if scope in {None, 'warehouse'} and (targets is None or 'warehouse' in targets):
        queries.append(select(*operation_columns('cleanup_receipt', WarehouseLot, WarehouseLot.warehouse_order_id,
            literal('完成转仓到料'), WarehouseLot.quantity)).where(WarehouseLot.cleanup_handoff_id.is_not(None)))
        sales = sales_shipment_index(received_only=True).subquery()
        queries.append(select(literal('sales').label('kind'), sales.c.id, literal(None).label('order_id'),
            literal('销售出库').label('label'), sales.c.quantity, literal(None).label('actor_id'),
            sales.c.created_at, sales.c.note,
            literal(None).label('revoked_at'), literal(None).label('revoked_by'), literal(None).label('revoke_reason'),
            literal(None).label('input_material')))
        queries.append(select(*operation_columns('manual_stock', WarehouseLot, literal(None),
            literal('无来源入库'), WarehouseLot.quantity)).where(WarehouseLot.warehouse_order_id.is_(None)))
        queries.append(select(*operation_columns('frozen_receipt', WarehouseLot, WarehouseLot.warehouse_order_id,
            literal('冻结转仓到料'), WarehouseLot.quantity)).where(WarehouseLot.frozen_issue_id.is_not(None)))
        queries.append(select(*operation_columns('warehouse', WarehousePick, WarehousePick.route_warehouse_order_id,
            literal('仓库出料'), WarehousePick.handoff_quantity)).join(DepartmentHandoffTicket,
                DepartmentHandoffTicket.warehouse_pick_id == WarehousePick.id).where(DepartmentHandoffTicket.department_code == 'warehouse'))
    if scope in {None, 'warehouse', 'purchase'} and (targets is None or 'purchase' in targets):
        queries.append(select(*operation_columns('warehouse', WarehousePick, WarehousePick.route_warehouse_order_id,
            literal('外购出料'), WarehousePick.handoff_quantity)).join(DepartmentHandoffTicket,
                DepartmentHandoffTicket.warehouse_pick_id == WarehousePick.id).where(DepartmentHandoffTicket.department_code == 'purchase'))
        queries.append(select(*operation_columns('purchase', PurchaseOrder, PurchaseOrder.work_order_id,
            literal('采购'), PurchaseOrder.quantity)))
        queries.append(select(*operation_columns('purchase_receipt', PurchaseReceipt, PurchaseOrder.work_order_id,
            literal('采购到料'), PurchaseReceipt.quantity)).select_from(PurchaseReceipt)
            .join(PurchaseOrder, PurchaseOrder.id == PurchaseReceipt.purchase_order_id))
    if scope in {None, 'outsource'} and (targets is None or 'outsource' in targets):
        queries.extend(outsource_history_queries())
    return queries


def outsource_history_queries():
    queries = []
    for kind, model, normal_label, rework_label in [('outsource', OutsourceDispatch, '外发', '退货厂商'),
            ('outsource_return', OutsourceReturn, '厂商到料', '厂商返修回料')]:
        query = select(*operation_columns(kind, model,
            func.coalesce(DepartmentWorkOrderMovement.work_order_id, QcInspection.work_order_id),
            case((OutsourceDispatch.rework_receipt_id.is_not(None), rework_label), else_=normal_label),
            model.quantity, DepartmentWorkOrderMovement.input_material_node_id)).select_from(model)
        if kind == 'outsource_return':
            query = query.join(OutsourceDispatch, OutsourceDispatch.id == OutsourceReturn.dispatch_id)
        queries.append(query.outerjoin(DepartmentWorkOrderMovement, DepartmentWorkOrderMovement.id == OutsourceDispatch.receipt_id)
            .outerjoin(QcReworkEvent, QcReworkEvent.id == OutsourceDispatch.rework_receipt_id)
            .outerjoin(QcRepairCase, QcRepairCase.id == QcReworkEvent.ticket_id)
            .outerjoin(QcInspection, QcInspection.id == QcRepairCase.inspection_id))
    return queries


def load_records(session, model, ids):
    if not ids:
        return {}
    return {row.id: row for row in session.scalars(select(model).where(model.id.in_(ids)))}


def ledger_context(session, rows):
    records = {kind: load_records(session, model, {row.id for row in rows if row.kind == kind})
               for kind, model in OPERATION_MODELS.items()}
    movements, inspections = records['movement'], records['inspection']
    ticket_ids = ({row.ticket_id for row in movements.values() if row.ticket_id is not None}
                  | {row.source_ticket_id for row in inspections.values() if row.source_ticket_id is not None}
                  | {row.handoff_id for row in records['qc_receipt'].values()} | {row.cleanup_handoff_id for row in records['cleanup_receipt'].values()})
    assignment_receipts = load_records(session, QcReceipt, {row.qc_receipt_id for row in records['qc_assignment'].values()})
    ticket_ids.update(row.handoff_id for row in assignment_receipts.values())
    pick_ids = ({row.id for row in records['warehouse'].values()} | {row.warehouse_pick_id for row in movements.values() if row.warehouse_pick_id}
                | {row.source_pick_id for row in inspections.values() if row.source_pick_id})
    return_ids = {row.source_return_id for row in inspections.values() if row.source_return_id}
    rework_ids = {row.id for row in records['rework'].values() if row.action == 'return'} | return_ids
    case_ids = {row.ticket_id for row in records['rework'].values() if row.action == 'receive'}
    tickets = list(session.scalars(select(DepartmentHandoffTicket).where(or_(
        DepartmentHandoffTicket.id.in_(ticket_ids),
        DepartmentHandoffTicket.warehouse_pick_id.in_(pick_ids),
        DepartmentHandoffTicket.rework_event_id.in_(rework_ids),
        DepartmentHandoffTicket.repair_case_id.in_(case_ids),
        DepartmentHandoffTicket.issue_movement_id.in_({row.id for row in movements.values() if row.direction == 'issue'})))))
    issues = load_records(session, DepartmentWorkOrderMovement, {row.issue_movement_id for row in tickets}
        | {row.frozen_issue_id for row in records['frozen_receipt'].values()})
    dispatches = dict(records['outsource'])
    dispatches.update(load_records(session, OutsourceDispatch,
        {row.dispatch_id for row in records['outsource_return'].values()} - set(dispatches)))
    order_ids = ({row.order_id for row in rows if row.order_id is not None} | {row.work_order_id for row in issues.values()}
                 | {row.target_work_order_id for row in tickets}
                 | {row.target_order_id for row in records['warehouse'].values()})
    orders = load_records(session, DepartmentWorkOrder, order_ids)
    refs = route_references(session, route_keys={route_key(order) for order in orders.values()})
    names = operation_names(session)
    repair_departments = dict(session.execute(select(QcRepairCase.id, QcInspection.repair_department_code)
        .select_from(QcRepairCase).join(QcInspection, QcInspection.id == QcRepairCase.inspection_id)
        .where(QcRepairCase.id.in_({row.ticket_id for row in records['rework'].values()}))).all()) if records['rework'] else {}
    contexts = handoff_contexts(session, {item_key(order) for order in orders.values()})
    order_departments = {order.id: task_operation_label(contexts[item_key(order)], order) for order in orders.values()}
    return_ids = {row.source_return_id for row in inspections.values() if row.source_return_id is not None}
    return_sources = dict(session.execute(select(QcReworkEvent.id, QcInspection.repair_department_code)
        .select_from(QcReworkEvent)
        .join(QcRepairCase, QcRepairCase.id == QcReworkEvent.ticket_id)
        .join(QcInspection, QcInspection.id == QcRepairCase.inspection_id)
        .where(QcReworkEvent.id.in_(return_ids))).all()) if return_ids else {}
    ticket_references = {}
    for ticket in tickets:
        for field in ('id', 'warehouse_pick_id', 'issue_movement_id', 'rework_event_id', 'repair_case_id'):
            value = getattr(ticket, field)
            if value is not None:
                ticket_references.setdefault((field, value), []).append(ticket.id)
    return {'assignment_receipts': assignment_receipts, 'records': records, 'tickets': {row.id: row for row in tickets},
        'ticket_references': ticket_references,
        'by_issue': {row.issue_movement_id: row for row in tickets}, 'issues': issues,
        'dispatches': dispatches, 'orders': orders, 'departments': order_departments,
        'names': names, 'return_sources': return_sources, 'repair_departments': repair_departments,
        'finished_orders': {order.id for order in orders.values() if refs[route_key(order)].department_code == 'finished'}}


def ticket_sender(context, ticket_id):
    ticket = context['tickets'][ticket_id]
    return context['departments'][context['issues'][ticket.issue_movement_id].work_order_id]


def event_details(row, context):
    event = context['records'][row.kind][row.id]
    note = event.note
    if row.kind == 'cleanup_receipt':
        return context['names'].get(event.source_department_code, ''), (event.processing_status or '') + (f' · {note}' if note else '')
    counterpart = ''
    if row.kind == 'qc_assignment':
        counterpart = f'QC工人{event.worker_name}'
    elif row.kind == 'qc_receipt':
        counterpart = context['names'][context['tickets'][event.handoff_id].department_code]
    elif row.kind == 'assignment':
        counterpart = f'{event.worker_name} · {event.process_name}'
    elif row.kind == 'movement':
        if event.assignment_id is not None:
            note = f'派工单 PG-{event.assignment_id:08d}' + (f' · {note}' if note else '')
        if event.piecework_process:
            note = f'工艺：{event.piecework_process}' + (f' · {note}' if note else '')
        if event.direction == 'receipt':
            counterpart = ticket_sender(context, event.ticket_id) if event.ticket_id is not None else (
                context['names']['warehouse'] if event.warehouse_pick_id is not None else '无来源到料')
        else:
            ticket = context['by_issue'].get(event.id)
            if event.freeze_to_warehouse:
                counterpart = '半成品仓'
                note = event.processing_status + (f' · {note}' if note else '')
            else:
                counterpart = '报废仓' if event.quality_status == 'scrap' else context['departments'].get(ticket.target_work_order_id, '终端出料') if ticket else '终端出料'
    elif row.kind == 'inspection':
        if event.source_ticket_id is not None:
            counterpart = ticket_sender(context, event.source_ticket_id)
        elif event.source_pick_id is not None:
            counterpart = context['names']['warehouse']
        else:
            counterpart = context['names'][context['return_sources'][event.source_return_id]]
        note = f'合格 {event.good_quantity} / 报废 {event.scrap_quantity} / 返修 {event.rework_quantity} / 遗失 {event.lost_quantity}' + (f' · {note}' if note else '')
    elif row.kind == 'rework':
        if event.worker_name:
            note = f'返修工人：{event.worker_name}' + (f' · {note}' if note else '')
        counterpart = context['names']['warehouse'] if any(ticket.rework_event_id == event.id and ticket.target_department_code == 'warehouse' for ticket in context['tickets'].values()) else context['names']['qc']
    elif row.kind == 'warehouse':
        counterpart = context['departments'][event.target_order_id]
    elif row.kind == 'frozen_receipt':
        counterpart = context['departments'][event.warehouse_order_id]
        note = event.processing_status + (f' · {note}' if note else '')
    elif row.kind in {'purchase', 'purchase_receipt'}:
        counterpart = f'采购 #{event.purchase_order_id}' if row.kind == 'purchase_receipt' else context['names']['purchase']
    else:
        dispatch = context['dispatches'][event.dispatch_id] if row.kind == 'outsource_return' else event
        counterpart = dispatch.vendor
        process = OUTSOURCE_PROCESS_NAMES[dispatch.process]
        note = process + (f' · {note}' if note else '')
    return counterpart, note


def event_handoff(row, context, counterpart):
    event = context['records'][row.kind][row.id]
    department = context['departments'][row.order_id]
    if row.kind in {'purchase', 'inspection'}:
        return '—'
    if row.kind == 'warehouse':
        source, target = context['names']['purchase' if row.label == '外购出料' else 'warehouse'], counterpart
    elif row.kind == 'cleanup_receipt':
        source, target = counterpart, context['names']['warehouse']
    elif row.kind == 'frozen_receipt':
        source = context['departments'][context['issues'][event.frozen_issue_id].work_order_id]
        target = context['names']['warehouse']
    elif row.kind == 'purchase_receipt':
        source, target = context['names']['purchase'], context['names']['warehouse']
    elif row.kind == 'rework':
        repair_department = context['names'][context['repair_departments'][event.ticket_id]]
        source, target = (context['names']['qc'], repair_department) if event.action == 'receive' else (repair_department, counterpart)
    elif row.kind in {'outsource', 'outsource_return'}:
        source, target = (counterpart, context['names']['outsource']) if row.kind == 'outsource_return' else (context['names']['outsource'], counterpart)
    elif row.kind == 'qc_receipt' or (row.kind == 'movement' and event.direction == 'receipt'):
        source, target = counterpart, department
    else:
        source, target = department, counterpart
    return f'{source or "无来源"} → {target}'


def timestamp(value):
    return value.astimezone(BUSINESS_TIMEZONE).strftime('%Y-%m-%d %H:%M:%S') if value else None


def operation_label(row, context):
    if row.kind == 'movement':
        if context['records']['movement'][row.id].freeze_to_warehouse:
            return '冻结转仓出料'
        if context['records']['movement'][row.id].quality_status == 'scrap':
            return '报废出料'
        return {'receipt': '到料', 'issue': '出料'}[row.label]
    if row.kind == 'rework':
        return {'receive': '接收返修', 'return': '回交QC'}[row.label]
    if row.kind == 'inspection' and context['records']['inspection'][row.id].source_return_id is not None:
        return '复检'
    return row.label


def list_department_movements(page, page_size, *, department_scope, department_code=None, work_order_id=None, plan_no="", product="", date_from=None, date_to=None, table_filters=None):
    if not allows_department_filter(department_scope, department_code):
        raise DomainError('department_access_denied', '只能查看本部门流水', status_code=403)
    scope = department_code or department_scope
    with SessionLocal() as session:
        include_sales = scope in {None, 'warehouse'} and work_order_id is None
        if include_sales:
            session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        if scope is not None and not selected_operations(scope):
            raise DomainError('department_not_found', '生产部门不存在', status_code=404)
        operations = union_all(*history_queries(scope, department_scope)).subquery()
        if work_order_id is not None:
            load_scoped_order(session, work_order_id, department_scope)
            operations = select(operations).where(operations.c.order_id == work_order_id).subquery()
        query = select(operations)
        if plan_no.strip() or product.strip() or search_term(table_filters):
            condition = operations.c.order_id.in_(matching_material_orders(product, plan_no, search=search_term(table_filters)))
            if include_sales:
                document = DepartmentHandoffTicket
                matched = tuple_(document.customer_order_id, HandoffStockAllocation.product_id).in_(
                    matching_shipment_items(plan_no, product, search=search_term(table_filters)))
                sales = sales_shipment_index(received_only=True, matching=matched).subquery()
                condition = condition | ((operations.c.kind == 'sales') & operations.c.id.in_(select(sales.c.id)))
            if not plan_no.strip():
                manual_ids = select(WarehouseLot.id).where(or_(
                    WarehouseLot.product_label.icontains(search_term(table_filters) or product.strip(), autoescape=True),
                    WarehouseLot.material_label.icontains(search_term(table_filters) or product.strip(), autoescape=True)))
                condition = condition | ((operations.c.kind == 'manual_stock') & operations.c.id.in_(manual_ids))
            query = query.where(condition)
        operations = filter_dates(query, operations.c.created_at, date_from, date_to, timestamp=True).subquery()
        total = session.scalar(select(func.count()).select_from(operations)) or 0
        rows = session.execute(select(operations).order_by(*time_ordering(table_filters, {'created_at': operations.c.created_at}, (func.date_trunc('second', operations.c.created_at), operations.c.id, operations.c.kind))).offset((page-1)*page_size).limit(page_size)).all()
        if not rows:
            return [], total
        context = ledger_context(session, rows)
        blockers = ledger_revocation_blockers(session, context['records']) if department_scope else {}
        orders = context['orders']
        order_ids = {row.order_id for row in rows if row.order_id is not None}
        items = plan_items(session, {item_key(orders[order_id]) for order_id in order_ids}, with_design=True)
        contexts = {key: plan_material_context(item) for key, item in items.items()}
        labels = order_labels(session, order_ids, items=items, contexts=contexts)
        users = usernames_by_ids(session, {row.actor_id for row in rows if row.actor_id is not None} | {row.revoked_by for row in rows if row.revoked_by})
        printable = [record for record in context['records']['movement'].values() if record.revoked_at is None]
        prints = {record['id']: record for record in serialize_movements(session, printable)}
        result = []
        sales = serialize_sales_shipments(session, {row.id for row in rows if row.kind == 'sales'})
        for row in rows:
            if row.kind == 'sales':
                record = sales[row.id]
                shipped = [line for line in record['sales_lines'] if line['status'] == 'received']
                codes = '、'.join(dict.fromkeys(line['factory_code'] for line in shipped))
                products = '、'.join(dict.fromkeys(line['product_name'] for line in shipped))
                versions = '、'.join(dict.fromkeys(line['version_value'] for line in shipped))
                result.append({'kind': 'sales', 'id': row.id, 'label': '销售出库', 'version_value': versions, 'ticket_nos': [record['ticket_no']], 'plan_no': '', 'order_no': record['order_no'],
                    'product': f'{codes} · {products}', 'material': '成品',
                    'quantity': str(row.quantity), 'created_at': timestamp(row.created_at), 'actor_username': record['issued_actor'],
                    'note': row.note, 'handoff': f"{record['source_department']} → {record['target_department']}", 'revoked_at': None, 'revoked_by': None, 'revoke_reason': None,
                    'movement': None, 'can_revoke': False, 'revoke_blocker': '已出库的数量不可撤回'})
                continue
            if row.kind == 'manual_stock':
                lot = context['records']['manual_stock'][row.id]
                blocker = manual_stock_blocker(session, lot, department_scope)
                result.append({'kind': row.kind, 'id': row.id, 'label': '无来源入库',
                    'version_value': lot.version_value, 'ticket_nos': [], 'plan_no': '—', 'product': lot.product_label, 'material': lot.material_label,
                    'quantity': str(row.quantity), 'created_at': timestamp(row.created_at),
                    'actor_username': users[row.actor_id], 'note': f'仓位：{STOCK_LOCATIONS[lot.stock_location]}' + (f' · {row.note}' if row.note else ''), 'handoff': f'无来源 → {context["names"]["warehouse"]}',
                    'revoked_at': timestamp(row.revoked_at), 'revoked_by': users.get(row.revoked_by),
                    'revoke_reason': row.revoke_reason, 'movement': None,
                    'can_revoke': blocker is None, 'revoke_blocker': blocker})
                continue
            label, order = labels[row.order_id], orders[row.order_id]
            material = label['material']
            if row.input_material is not None:
                route = contexts[item_key(order)]
                material = f"{material_number(route, row.input_material)} · {route['materials'][row.input_material]}"
            if row.kind == 'movement':
                output = context['records']['movement'][row.id].output_material_node_id
                if output is not None:
                    route = contexts[item_key(order)]
                    material = f"{material_number(route, output)} · {route['materials'][output]}"
            display_quantity = row.quantity
            ticket = context['by_issue'].get(row.id) if row.kind == 'movement' else None
            finished = order.id in context['finished_orders']
            if ticket is not None and ticket.target_work_order_id in context['finished_orders']:
                finished = True
                display_quantity = ticket.quantity
            if row.kind == 'warehouse':
                finished = context['records']['warehouse'][row.id].target_order_id in context['finished_orders']
            if finished:
                material = f"{items[item_key(order)].factory_code} · 成品"
            counterpart, note = event_details(row, context)
            if ticket is not None and ticket.source_units_per_item > 1:
                note = f'上游用量 {row.quantity}（每件 {ticket.source_units_per_item}）' + (f' · {note}' if note else '')
            if row.kind == 'warehouse':
                pick = context['records']['warehouse'][row.id]
                if pick.source_units_per_item > 1:
                    note = f'上游用量 {pick.quantity}（每件 {pick.source_units_per_item}）' + (f' · {note}' if note else '')
            blocker = revocation_blocker(session, row.kind, context['records'][row.kind][row.id], order,
                department_scope=department_scope, plan_status=label['plan_status'], blockers=blockers)
            movement = None
            if row.kind == 'movement' and row.id in prints:
                item = items[item_key(order)]
                movement = prints[row.id] | {'kind': 'movement', 'plan_no': label['plan_no'],
                    'factory_code': item.factory_code, 'product_name': item.product_name,
                    'department_name': context['departments'][row.order_id]}
            result.append({'kind': row.kind, 'id': row.id, 'label': operation_label(row, context),
                'version_value': items[item_key(order)].version_value, 'ticket_nos': ledger_ticket_numbers(row, context), 'plan_no': label['plan_no'], 'product': label['product'], 'material': material,
                'quantity': str(display_quantity), 'created_at': timestamp(row.created_at),
                'actor_username': users[row.actor_id], 'note': note, 'handoff': event_handoff(row, context, counterpart),
                'revoked_at': timestamp(row.revoked_at), 'revoked_by': users.get(row.revoked_by),
                'revoke_reason': row.revoke_reason, 'movement': movement,
                'can_revoke': blocker is None, 'revoke_blocker': blocker})
        return result, total


def ledger_ticket_numbers(row, context):
    record = context['records'][row.kind][row.id]
    references = []
    if row.kind == 'cleanup_receipt':
        references = [('id', record.cleanup_handoff_id)]
    elif row.kind == 'movement':
        references = [('id', record.ticket_id), ('warehouse_pick_id', record.warehouse_pick_id)]
        if record.direction == 'issue':
            references.append(('issue_movement_id', record.id))
    elif row.kind == 'qc_receipt':
        references = [('id', record.handoff_id)]
    elif row.kind == 'qc_assignment':
        references = [('id', context['assignment_receipts'][record.qc_receipt_id].handoff_id)]
    elif row.kind == 'inspection':
        references = [('id', record.source_ticket_id), ('warehouse_pick_id', record.source_pick_id),
                      ('rework_event_id', record.source_return_id)]
    elif row.kind == 'warehouse':
        references = [('warehouse_pick_id', record.id)]
    elif row.kind == 'rework':
        references = [('repair_case_id', record.ticket_id)] if record.action == 'receive' else [('rework_event_id', record.id)]
    ids = {ticket_id for reference in references for ticket_id in context['ticket_references'].get(reference, ())}
    return [f'JT-{ticket_id:08d}' for ticket_id in sorted(ids)]
