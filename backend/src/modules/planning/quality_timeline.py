"""Read-only batch lineage and causally ordered inspection/rework events."""

from domain.production_scope import workshop_scope
from domain.time import BUSINESS_TIMEZONE
from sqlalchemy import func, literal, or_, tuple_
from sqlalchemy.orm import aliased

from modules.planning.current_records import select_current
from modules.planning.handoff_lifecycle import handoff_number
from modules.planning.persistence import (
    DepartmentHandoffTicket,
    WorkshopAssignment,
    QcInspection,
    QcRepairCase,
    QcReworkEvent,
)


from modules.planning.plan_design import order_target_filter


def batch_page(session, page, page_size, *, scope):
    shops = workshop_scope(scope)
    allowed = (order_target_filter(QcInspection.work_order_id, scope),
        QcInspection.assignment_id.in_(select_current(WorkshopAssignment.id).where(WorkshopAssignment.workshop_code.in_(shops))) if shops is not None else True)
    roots = select_current(QcInspection.source_ticket_id, QcInspection.source_pick_id,
        func.min(QcInspection.id).label('first_id')).where(QcInspection.source_return_id.is_(None), *allowed).group_by(
        QcInspection.source_ticket_id, QcInspection.source_pick_id).subquery()
    total = session.scalar(select_current(func.count()).select_from(roots)) or 0
    selected = session.execute(select_current(roots).order_by(roots.c.first_id.desc()).offset((page-1)*page_size).limit(page_size)).all()
    if not selected:
        return [], total
    keys = {(row.source_ticket_id or 0, row.source_pick_id or 0) for row in selected}
    ids = list(session.scalars(select_current(QcInspection.id).where(QcInspection.source_return_id.is_(None), *allowed,
        tuple_(func.coalesce(QcInspection.source_ticket_id, 0), func.coalesce(QcInspection.source_pick_id, 0)).in_(keys)).order_by(QcInspection.id.desc())))
    return ids, total


def batch_history(session, root_ids):
    lineage = select_current(QcInspection.id.label('root_id'), QcInspection.id.label('inspection_id'),
        literal(0).label('round')).where(QcInspection.id.in_(root_ids)).cte('qc_lineage', recursive=True)
    child = aliased(QcInspection)
    descendants = select_current(lineage.c.root_id, child.id, (lineage.c.round + 1).label('round')).select_from(lineage)\
        .join(QcRepairCase, QcRepairCase.inspection_id == lineage.c.inspection_id)\
        .join(QcReworkEvent, (QcReworkEvent.ticket_id == QcRepairCase.id) & (QcReworkEvent.action == 'return'))\
        .join(child, child.source_return_id == QcReworkEvent.id)
    lineage = lineage.union_all(descendants)
    records = session.execute(select_current(lineage.c.root_id, lineage.c.round, QcInspection).select_from(lineage)
        .join(QcInspection, QcInspection.id == lineage.c.inspection_id)
        .order_by(lineage.c.root_id, lineage.c.round, QcInspection.id)).all()
    reworks = session.execute(select_current(QcRepairCase, QcReworkEvent).outerjoin(
        QcReworkEvent, QcReworkEvent.ticket_id == QcRepairCase.id)
        .where(QcRepairCase.inspection_id.in_({record.id for _, _, record in records}))).all()
    documents = list(session.scalars(select_current(DepartmentHandoffTicket).where(or_(
        DepartmentHandoffTicket.id.in_({r.source_ticket_id for _, _, r in records}),
        DepartmentHandoffTicket.warehouse_pick_id.in_({r.source_pick_id for _, _, r in records}),
        DepartmentHandoffTicket.rework_event_id.in_({r.source_return_id for _, _, r in records} | {e.id for _, e in reworks if e is not None}),
        DepartmentHandoffTicket.repair_case_id.in_({c.id for c, _ in reworks})))))
    stock_cases = {d.repair_case_id: d for d in documents if d.payload.get('completion_transfer') and d.repair_case_id is not None}
    return_docs = {d.rework_event_id: d for d in documents if d.payload.get('completion_transfer') and d.rework_event_id is not None}
    for case, event in reworks:
        if event is not None and event.id in return_docs:
            stock_cases[case.id] = return_docs[event.id]
    stock_inspections = {case.inspection_id: stock_cases[case.id].status for case, _ in reworks if case.id in stock_cases}
    for _, _, record in records:
        record.stock_transfer_status = stock_inspections.get(record.id)
    by_pick = {d.warehouse_pick_id: handoff_number(d.id) for d in documents}
    by_return = {d.rework_event_id: handoff_number(d.id) for d in documents}
    by_case = {d.repair_case_id: handoff_number(d.id) for d in documents}
    qc_workers = dict(session.execute(select_current(WorkshopAssignment.id, WorkshopAssignment.worker_name).where(WorkshopAssignment.id.in_({record.assignment_id for _, _, record in records}))).all())
    for _, _, record in records:
        record.qc_worker_name = qc_workers[record.assignment_id]
        record.handoff_source_ref = handoff_number(record.source_ticket_id) if record.source_ticket_id is not None else (
            by_pick[record.source_pick_id] if record.source_pick_id is not None else by_return[record.source_return_id])
    for case, event in reworks:
        case.handoff_number = by_case[case.id]
        if event is not None:
            event.handoff_number = by_case[case.id] if event.action == 'receive' else by_return[event.id]
    return records, reworks


def event_time(value):
    return value.astimezone(BUSINESS_TIMEZONE).strftime('%Y-%m-%d %H:%M:%S')


def inspection_row(record, labels, users, departments):
    source = record.handoff_source_ref
    return dict(id=record.id, source_ref=source, qc_worker_name=record.qc_worker_name, **labels[record.work_order_id],
        repair_kind=record.repair_kind, repair_worker_name=record.repair_worker_name,
        quantity=str(record.good_quantity + record.scrap_quantity + record.rework_quantity + record.lost_quantity),
        good_quantity=str(record.good_quantity), scrap_quantity=str(record.scrap_quantity),
        lost_quantity=str(record.lost_quantity), rework_quantity=str(record.rework_quantity),
        repair_department=departments[record.repair_department_code] if record.repair_department_code else '',
        actor_username=users[record.actor_user_id], created_at=event_time(record.created_at), note=record.note)


def inspection_event(record, round_number, ticket_id, labels, users, departments):
    row = inspection_row(record, labels, users, departments)
    return {'worker_id': None, 'worker_name': '', 'key': f'inspection:{record.id}', 'kind': 'inspection', 'round': round_number,
        'created_at': row['created_at'], 'actor_username': row['actor_username'], 'note': row['note'],
        'quantity': row['quantity'], 'department': row['department'],
        'ticket_no': ticket_id or '', 'inspection': row,
        'repaired_quantity': '0', 'unrepaired_quantity': '0'}


def repair_event(event, round_number, department, users):
    return {'worker_id': event.worker_id, 'worker_name': event.worker_name, 'key': f'rework:{event.id}', 'kind': event.action, 'round': round_number + 1,
        'created_at': event_time(event.created_at), 'actor_username': users[event.actor_user_id],
        'note': event.note, 'quantity': str(event.quantity), 'department': department,
        'ticket_no': event.handoff_number,
        'repaired_quantity': str(event.repaired_quantity), 'unrepaired_quantity': str(event.unrepaired_quantity),
        'inspection': None}


def batch_status(record, events):
    stock_status = getattr(record, 'stock_transfer_status', None)
    if stock_status:
        return 'stocked' if stock_status == 'received' else 'awaiting_stock'
    if not record.rework_quantity:
        return 'finished'
    actions = {event.action for event in events}
    if 'return' in actions:
        return 'awaiting_reinspection'
    return 'repairing' if 'receive' in actions else 'awaiting_repair_receipt'


def build_batches(root_ids, records, reworks, labels, users, departments):
    tickets, repair_events = {}, {}
    for ticket, event in reworks:
        tickets[ticket.inspection_id] = ticket.handoff_number
        if event is not None:
            repair_events.setdefault(ticket.inspection_id, []).append(event)
    batches = {}
    for root_id, round_number, record in records:
        event = inspection_event(record, round_number, tickets.get(record.id), labels, users, departments)
        if root_id not in batches:
            row = event['inspection']
            batches[root_id] = {'id': root_id, 'source_ref': row['source_ref'],
                'version_value': row['version_value'], 'plan_no': row['plan_no'], 'product': row['product'], 'material': row['material'],
                'quantity': row['quantity'], 'events': []}
        batch = batches[root_id]
        batch['events'].append(event)
        repairs = sorted(repair_events.get(record.id, []), key=lambda item: (item.action != 'receive', item.created_at, item.id))
        batch['events'].extend(repair_event(item, round_number, event['inspection']['repair_department'], users) for item in repairs)
        batch['status'] = batch_status(record, repairs)
    grouped = {}
    for root_id in root_ids:
        batch = batches[root_id]
        existing = grouped.get(batch['source_ref'])
        if existing is None:
            grouped[batch['source_ref']] = dict(batch)
        else:
            existing['quantity'] = str(int(existing['quantity']) + int(batch['quantity']))
            existing['events'] = existing['events'] + batch['events']
            if batch['status'] != 'finished':
                existing['status'] = batch['status']
    for batch in grouped.values():
        batch['events'].sort(key=lambda event: (event['round'], event['created_at'], event['key']))
    return list(grouped.values())
