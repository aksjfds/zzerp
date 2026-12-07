"""Worker-attributed piecework quantities and complete QC evidence."""

from database import SessionLocal
from domain.production_scope import execution_scope
from query_filters import search_term
from sqlalchemy import or_, select, union
from sqlalchemy.orm import aliased

from modules.errors import DomainError
from modules.organization.staff_api import worker_page
from modules.identity.read_api import usernames_by_ids
from modules.organization.read_api import operation_names
from modules.planning.current_records import select_current
from modules.planning.persistence import (
    DepartmentHandoffTicket,
    DepartmentWorkOrderMovement,
    QcInspection,
    QcRepairCase,
    QcReworkEvent,
)
from modules.planning.quality_queries import order_labels
from modules.planning.quality_timeline import batch_history, build_batches, event_time


def ticket_results(issue, ticket_id, batch, label, *, source_quantity=None):
    events = batch['events'] if batch else []
    owner, counting = issue.worker_id if issue is not None else None, True
    quantity = (issue.quantity if source_quantity is None else source_quantity) if owner else 0
    totals = {owner: {'quantity': quantity, 'good': 0, 'scrap': 0, 'lost': 0, 'defective': 0, 'transferred': 0, 'first_only': False}}
    for event in events:
        if event['kind'] == 'return' and event['worker_id'] is not None:
            worker, quantity = event['worker_id'], int(event['quantity'])
            if worker != owner:
                if owner:
                    totals[owner]['transferred'] += quantity
                totals[owner]['first_only'] = True
                owner = worker
                totals.setdefault(owner, {'quantity': 0, 'good': 0, 'scrap': 0, 'lost': 0, 'defective': 0, 'transferred': 0, 'first_only': False})
                totals[owner]['quantity'] += quantity
            counting = True
        record = event['inspection']
        if record and counting and owner:
            totals[owner]['good'] += int(record['good_quantity'])
            totals[owner]['scrap'] += int(record['scrap_quantity'])
            totals[owner]['lost'] += int(record['lost_quantity'])
            totals[owner]['defective'] += int(record['scrap_quantity']) + int(record['rework_quantity'])
            if record['repair_kind'] == 'cross':
                totals[owner]['first_only'] = True
                counting = False
    return {worker: {'id': batch['source_ref'] if batch else f'JT-{ticket_id:08d}', 'ticket_no': batch['source_ref'] if batch else f'JT-{ticket_id:08d}', 'quantity': str(value['quantity']),
        'piecework_process': issue.piecework_process if issue is not None else '',
        'lost_quantity': str(value['lost']), 'defective_quantity': str(value['defective']), 'good_quantity': str(value['good']), 'scrap_quantity': str(value['scrap']),
        'unsettled_quantity': str(value['quantity'] - value['good'] - value['scrap'] - value['lost'] - value['transferred']),
        'first_only': value['first_only'], 'created_at': event_time(issue.created_at) if issue is not None else events[0]['created_at'], 'note': issue.note if issue is not None else '',
        'version_value': label['version_value'], 'plan_no': label['plan_no'], 'product': label['product'], 'material': label['material'],
        'events': events} for worker, value in totals.items() if worker}


def return_worker_roots(workers):
    chain = select_current(QcInspection.id, QcInspection.source_ticket_id, QcInspection.source_return_id, QcInspection.source_pick_id,
        QcReworkEvent.worker_id).select_from(QcReworkEvent).join(QcRepairCase,
        QcRepairCase.id == QcReworkEvent.ticket_id).join(QcInspection, QcInspection.id == QcRepairCase.inspection_id).where(
            QcReworkEvent.action == 'return', QcReworkEvent.worker_id.in_(workers)).cte('worker_roots', recursive=True)
    parent = aliased(QcInspection)
    chain = chain.union_all(select_current(parent.id, parent.source_ticket_id, parent.source_return_id, parent.source_pick_id, chain.c.worker_id)
        .select_from(chain).join(QcReworkEvent, QcReworkEvent.id == chain.c.source_return_id)
        .join(QcRepairCase, QcRepairCase.id == QcReworkEvent.ticket_id)
        .join(parent, parent.id == QcRepairCase.inspection_id))
    return select(chain.c.id, chain.c.source_ticket_id, chain.c.source_pick_id, chain.c.worker_id).where(
        chain.c.source_return_id.is_(None)).subquery()


def worker_piecework(page, page_size, worker_name, *, department_scope, plan_no="", product="", process="", table_filters=None):
    if department_scope not in {None, 'surface'}:
        raise DomainError('worker_piecework_denied', '仅磨房或业务可查看工人计件结果', status_code=403)
    targets = execution_scope(department_scope)
    if targets is not None and 'grinding' not in targets:
        return [], 0
    with SessionLocal() as session:
        all_ids = union(select_current(DepartmentWorkOrderMovement.worker_id).where(DepartmentWorkOrderMovement.document_type == 'piecework'),
            select_current(QcReworkEvent.worker_id).where(QcReworkEvent.action == 'return', QcReworkEvent.worker_id.is_not(None))).subquery()
        workers, total = worker_page(session, select(all_ids.c.worker_id), page, page_size, '' if search_term(table_filters) else worker_name, scope=department_scope)
        filtering = bool(plan_no.strip() or product.strip() or process.strip() or search_term(table_filters))
        if filtering and total:
            workers, _ = worker_page(session, select(all_ids.c.worker_id), 1, total, '' if search_term(table_filters) else worker_name, scope=department_scope)
        if not workers:
            return [], total
        returns = return_worker_roots(workers)
        issues = session.execute(select_current(DepartmentWorkOrderMovement, DepartmentHandoffTicket.id)
            .join(DepartmentHandoffTicket, DepartmentHandoffTicket.issue_movement_id == DepartmentWorkOrderMovement.id)
            .where(or_((DepartmentWorkOrderMovement.document_type == 'piecework') & DepartmentWorkOrderMovement.worker_id.in_(workers),
                DepartmentHandoffTicket.id.in_(select(returns.c.source_ticket_id).where(returns.c.worker_id.in_(workers)))))
            .order_by(DepartmentWorkOrderMovement.id.desc())).all()
        warehouse_roots = list(session.scalars(select_current(QcInspection).where(QcInspection.id.in_(
            select(returns.c.id).where(returns.c.worker_id.in_(workers), returns.c.source_pick_id.is_not(None))))))
        roots = list(session.scalars(select_current(QcInspection.id).where(QcInspection.source_ticket_id.in_({ticket for _, ticket in issues}))))
        roots.extend(row.id for row in warehouse_roots)
        history, reworks = batch_history(session, roots) if roots else ([], [])
        labels = order_labels(session, {issue.work_order_id for issue, _ in issues} | {record.work_order_id for _, _, record in history} | {row.work_order_id for row in warehouse_roots})
        users = usernames_by_ids(session, {record.actor_user_id for _, _, record in history} | {event.actor_user_id for _, event in reworks if event is not None})
        batches = build_batches(roots, history, reworks, labels, users, operation_names(session))
        by_ticket = {batch['source_ref']: batch for batch in batches}
        groups = {worker_id: {'worker_id': worker_id, 'worker_name': name, 'tickets': []} for worker_id, name in workers.items()}
        for issue, ticket in issues:
            for worker, result in ticket_results(issue, ticket, by_ticket.get(f'JT-{ticket:08d}'), labels[issue.work_order_id]).items():
                if worker in groups:
                    groups[worker]['tickets'].append(result)
        for row in warehouse_roots:
            for worker, result in ticket_results(None, row.source_pick_id, by_ticket[row.handoff_source_ref], labels[row.work_order_id]).items():
                if worker in groups:
                    groups[worker]['tickets'].append(result)
        if filtering:
            for group in groups.values():
                group['tickets'] = [ticket for ticket in group['tickets'] if (
                    plan_no.strip().casefold() in ticket['plan_no'].casefold()
                    and product.strip().casefold() in (ticket['product'] + ' ' + ticket['material']).casefold()
                    and process.strip().casefold() in ticket['piecework_process'].casefold()
                    and (not search_term(table_filters) or any(search_term(table_filters).casefold() in value.casefold() for value in (group['worker_name'], ticket['plan_no'], ticket['product'], ticket['material'], ticket['piecework_process']))))]
            groups = {key: group for key, group in groups.items() if group['tickets']}
            total = len(groups)
        for group in groups.values():
            for key in ['quantity', 'good_quantity', 'scrap_quantity', 'lost_quantity', 'defective_quantity', 'unsettled_quantity']:
                group[key] = str(sum(int(ticket[key]) for ticket in group['tickets']))
        result = list(groups.values())
        return (result[(page - 1) * page_size:page * page_size] if filtering else result), total
