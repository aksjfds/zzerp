"""Batched department report facts, reusing handoff receipts and QC attribution."""

from datetime import datetime, time

from domain.production_scope import execution_scope, workshop_scope
from domain.outsourcing import OUTSOURCE_PROCESS_NAMES
from domain.time import BUSINESS_TIMEZONE, business_iso
from sqlalchemy import func, or_, select, tuple_

from modules.identity.read_api import usernames_by_ids
from modules.organization.read_api import operation_names
from modules.organization.staff_api import workshop_worker_ids
from modules.planning.current_records import select_current
from modules.planning.handoff_lifecycle import handoff_number
from modules.planning.handoff_receipts import enrich_receipts
from modules.planning.material_tickets import handoff_statement, serialize_tickets
from modules.planning.persistence import (
    DepartmentHandoffTicket,
    DepartmentWorkOrder,
    DepartmentWorkOrderMovement,
    OutsourceDispatch,
    OutsourceReturn,
    ProductionPlan,
    WorkshopAssignment,
    QcInspection,
    QcReceipt,
    QcRepairCase,
    QcReworkEvent,
    WarehousePick,
)
from modules.planning.plan_design import order_target_filter
from modules.planning.quality_queries import order_labels
from modules.planning.quality_timeline import batch_history, build_batches
from modules.planning.worker_queries import return_worker_roots, ticket_results

TYPE_NAMES = {'normal': '普通交接', 'rework': '返修交接', 'return': '返修回交', 'warehouse': '仓库出料',
    'frozen': '冻结转仓', 'component': '配件转仓', 'scrap': '报废入仓', 'terminal': '终端出料'}


def dated(statement, column, filters):
    if filters.date_from:
        statement = statement.where(column >= datetime.combine(filters.date_from, time.min, BUSINESS_TIMEZONE))
    if filters.date_to:
        statement = statement.where(column <= datetime.combine(filters.date_to, time.max, BUSINESS_TIMEZONE))
    return statement


def order_filter(statement, filters):
    return statement.where(ProductionPlan.plan_no.in_(filters.plan_nos)) if filters.plan_nos else statement


def batches(session, statement, identity, timestamp, *, read_time=None, offset=0, size=200):
    after = None
    while True:
        query = statement.where(tuple_(timestamp, identity) > after) if after is not None else statement.offset(offset)
        rows = session.execute(query.order_by(timestamp, identity).limit(size)).all()
        if not rows:
            return
        yield rows
        last = rows[-1]
        after = ((read_time(last) if read_time else last[0].created_at), last[0].id)


def issue_rows(session, code, filters, *, offset=0, size=200):
    facts = handoff_statement(department_scope=code, department_code=code, direction='outgoing').subquery()
    statement = select_current(DepartmentHandoffTicket).where(
        DepartmentHandoffTicket.id.in_(select(facts.c.handoff_id)),
        DepartmentHandoffTicket.status.in_({'confirmed', 'received'}))
    if filters.plan_nos:
        statement = statement.where(DepartmentHandoffTicket.id.in_(select(facts.c.handoff_id).where(facts.c.plan_no.in_(filters.plan_nos))))
    statement = dated(statement, DepartmentHandoffTicket.confirmed_at, filters)
    for records in batches(session, statement, DepartmentHandoffTicket.id, DepartmentHandoffTicket.confirmed_at,
                           read_time=lambda row: row[0].confirmed_at, offset=offset, size=size):
        ids = {row[0].id for row in records}
        documents = session.execute(select_current(facts).where(facts.c.handoff_id.in_(ids))).all()
        by_id = {row['id']: row for row in enrich_receipts(session, serialize_tickets(session, documents))}
        for document, in records:
            row = by_id[document.id]
            received = row['receipt_quantity']
            yield {'product': f"{row['factory_code']} · {row['product_name']}", 'material': row['material_name'], 'material_no': row['material_no'], 'identity_finished': '1' if row['is_finished'] else '0',
                'version_value': row['version_value'], 'status': '已出料' if row['kind'] == 'terminal' else {'confirmed': '待接收', 'received': '已接收'}[row['status']], 'receiver': row['receipt_actor'], 'plan_no': row['plan_no'], 'ticket': row['ticket_no'],
                'type': '成品入库' if row['is_finished'] else '磨房计件' if row['document_type'] == 'piecework' else TYPE_NAMES[row['kind']],
                'target': row['target_department'],
                'quantity': str(row['quantity']), 'received': str(received) if received is not None else None,
                'actor': row['issued_actor'], 'time': row['issued_at'], 'received_at': row['receipt_at'],
                'note': f"交出：{row['issue_note'] or '—'}；接收：{row['receipt_note'] or '—'}"}


def qc_rows(session, filters, *, scope, offset=0, size=200):
    shops = workshop_scope(scope)
    statement = select_current(WorkshopAssignment, QcInspection, DepartmentHandoffTicket).select_from(WorkshopAssignment).outerjoin(
        QcInspection, QcInspection.assignment_id == WorkshopAssignment.id).join(QcReceipt, QcReceipt.id == WorkshopAssignment.qc_receipt_id).join(
        DepartmentHandoffTicket, DepartmentHandoffTicket.id == QcReceipt.handoff_id).join(
        DepartmentWorkOrder, DepartmentWorkOrder.id == WorkshopAssignment.work_order_id).join(
        ProductionPlan, ProductionPlan.id == DepartmentWorkOrder.production_plan_id)
    statement = dated(order_filter(statement, filters), WorkshopAssignment.created_at, filters).where(
        order_target_filter(WorkshopAssignment.work_order_id, scope), WorkshopAssignment.workshop_code.in_(shops) if shops is not None else True)
    for records in batches(session, statement, WorkshopAssignment.id, WorkshopAssignment.created_at, offset=offset, size=size):
        labels = order_labels(session, {row.work_order_id for row, _, _ in records})
        for assignment, inspection, document in records:
            quantities = {key: getattr(inspection, field) if inspection else 0 for key, field in (
                ('good', 'good_quantity'), ('scrap', 'scrap_quantity'), ('rework', 'rework_quantity'), ('lost', 'lost_quantity'))}
            inspected = sum(quantities.values())
            yield {key: str(value) for key, value in quantities.items()} | {
                **{key: labels[assignment.work_order_id][key] for key in ('product', 'material', 'plan_no', 'version_value')},
                'worker': assignment.worker_name, 'ticket': handoff_number(document.id), 'assignment': f'QC-{assignment.id:08d}',
                'round': '复检' if document.kind == 'rework' else '初检', 'quantity': str(assignment.quantity),
                'inspected': str(inspected), 'pending': str(assignment.quantity - inspected),
                'time': business_iso(assignment.created_at), 'inspected_at': business_iso(inspection.created_at) if inspection else None}


def outsource_rows(session, filters, *, scope, offset=0, size=200):
    targets = execution_scope(scope)
    if targets is not None and 'outsource' not in targets:
        return
    movement = DepartmentWorkOrderMovement
    statement = select_current(OutsourceDispatch, DepartmentWorkOrder, ProductionPlan).outerjoin(
        movement, movement.id == OutsourceDispatch.receipt_id).outerjoin(
        QcReworkEvent, QcReworkEvent.id == OutsourceDispatch.rework_receipt_id).outerjoin(
        QcRepairCase, QcRepairCase.id == QcReworkEvent.ticket_id).outerjoin(
        QcInspection, QcInspection.id == QcRepairCase.inspection_id).join(
        DepartmentWorkOrder, DepartmentWorkOrder.id == func.coalesce(movement.work_order_id, QcInspection.work_order_id)).join(
        ProductionPlan, ProductionPlan.id == DepartmentWorkOrder.production_plan_id)
    statement = dated(order_filter(statement, filters), OutsourceDispatch.created_at, filters)
    for records in batches(session, statement, OutsourceDispatch.id, OutsourceDispatch.created_at, offset=offset, size=size):
        ids = {row.id for row, _, _ in records}
        returned = {dispatch: (int(quantity), created) for dispatch, quantity, created in session.execute(select_current(
            OutsourceReturn.dispatch_id, func.sum(OutsourceReturn.quantity), func.max(OutsourceReturn.created_at)).where(
            OutsourceReturn.dispatch_id.in_(ids)).group_by(OutsourceReturn.dispatch_id))}
        labels = order_labels(session, {order.id for _, order, _ in records})
        users = usernames_by_ids(session, {row.actor_user_id for row, _, _ in records})
        for dispatch, order, _ in records:
            quantity, created = returned.get(dispatch.id, (0, None))
            yield {key: labels[order.id][key] for key in ('product', 'material', 'plan_no', 'version_value')} | {
                'type': '返修退货' if dispatch.rework_receipt_id else '普通外发', 'dispatch': str(dispatch.id),
                'process': OUTSOURCE_PROCESS_NAMES[dispatch.process], 'vendor': dispatch.vendor,
                'quantity': str(dispatch.quantity), 'returned': str(quantity), 'pending': str(dispatch.quantity - quantity),
                'time': business_iso(dispatch.created_at), 'returned_at': business_iso(created),
                'actor': users[dispatch.actor_user_id], 'note': dispatch.note}


def grinding_batches(session, issues, warehouse_roots, allowed_workers=None):
    roots = list(session.scalars(select_current(QcInspection.id).where(
        QcInspection.source_ticket_id.in_({ticket for _, ticket in issues}))))
    roots.extend(session.scalars(select_current(QcInspection.id).where(
        QcInspection.source_pick_id.in_({record.source_pick_id for record, _ in warehouse_roots}),
        QcInspection.source_return_id.is_(None))))
    history, reworks = batch_history(session, roots) if roots else ([], [])
    labels = order_labels(session, {issue.work_order_id for issue, _ in issues} | {r.work_order_id for _, _, r in history})
    users = usernames_by_ids(session, {r.actor_user_id for _, _, r in history} | {e.actor_user_id for _, e in reworks if e})
    departments = operation_names(session)
    source_records = [(issue, ticket, issue.work_order_id, issue.created_at,
                       [root for root, depth, record in history if depth == 0 and record.source_ticket_id == ticket])
                      for issue, ticket in issues]
    source_records.extend((None, record.source_pick_id, record.work_order_id, pick.created_at,
        [root for root, depth, inspection in history if depth == 0 and inspection.source_pick_id == record.source_pick_id])
        for record, pick in warehouse_roots)
    for issue, ticket, order_id, created, source_roots in source_records:
        totals, names, inspected_quantity = {}, {}, 0
        first = []
        for root in source_roots:
            branch = [row for row in history if row[0] == root]
            inspection_ids = {record.id for _, _, record in branch}
            repairs = [(case, event) for case, event in reworks if case.inspection_id in inspection_ids]
            batch = build_batches([root], branch, repairs, labels, users, departments)[0]
            initial = next(event['inspection'] for event in batch['events'] if event['kind'] == 'inspection' and event['round'] == 0)
            quantity = int(initial['quantity'])
            inspected_quantity += quantity
            first.append(initial)
            names.update({event['worker_id']: event['worker_name'] for event in batch['events'] if event.get('worker_id') is not None})
            results = ticket_results(issue, ticket, batch, labels[order_id], source_quantity=quantity)
            for worker_id, row in results.items():
                group = totals.setdefault(worker_id, row | {key: '0' for key in (
                    'quantity', 'good_quantity', 'scrap_quantity', 'defective_quantity', 'lost_quantity', 'unsettled_quantity')})
                for key in ('quantity', 'good_quantity', 'scrap_quantity', 'defective_quantity', 'lost_quantity', 'unsettled_quantity'):
                    group[key] = str(int(group[key]) + int(row[key]))
                group['first_only'] = group['first_only'] or row['first_only']
        if issue and issue.worker_id:
            names[issue.worker_id] = issue.worker_name
            missing = issue.quantity - inspected_quantity
            if missing > 0:
                group = totals.setdefault(issue.worker_id, ticket_results(issue, ticket, None, labels[order_id], source_quantity=0)[issue.worker_id])
                group['quantity'] = str(int(group['quantity']) + missing)
                group['unsettled_quantity'] = str(int(group['unsettled_quantity']) + missing)
        for worker_id, row in totals.items():
            if allowed_workers is not None and worker_id not in allowed_workers:
                continue
            original = issue is not None and worker_id == issue.worker_id
            yield {key: row[key] for key in ('product', 'material', 'plan_no', 'version_value')} | {
                'worker': names[worker_id], 'process': row['piecework_process'] or '—', 'ticket': row['ticket_no'],
                'quantity': row['quantity'], 'first_quantity': str(sum(int(r['quantity']) for r in first)) if original else '0',
                'first_good': str(sum(int(r['good_quantity']) for r in first)) if original else '0',
                'first_defective': str(sum(int(r['scrap_quantity']) + int(r['rework_quantity']) for r in first)) if original else '0',
                'good': row['good_quantity'], 'scrap': row['scrap_quantity'], 'lost': row['lost_quantity'],
                'defective': row['defective_quantity'], 'pending': row['unsettled_quantity'],
                'basis': '本人经手轮次，跨部门后续不计' if row['first_only'] else '本人经手结果', 'time': business_iso(created)}


def grinding_rows(session, filters, *, scope):
    targets = execution_scope(scope)
    if targets is not None and 'grinding' not in targets:
        return
    selected_workers = workshop_worker_ids(scope)
    allowed_workers = set(session.scalars(selected_workers)) if selected_workers is not None else None
    workers = select_current(QcReworkEvent.worker_id).where(QcReworkEvent.action == 'return', QcReworkEvent.worker_id.is_not(None))
    if allowed_workers is not None:
        workers = workers.where(QcReworkEvent.worker_id.in_(allowed_workers))
    returns = return_worker_roots(workers)
    statement = select_current(DepartmentWorkOrderMovement, DepartmentHandoffTicket.id).join(
        DepartmentHandoffTicket, DepartmentHandoffTicket.issue_movement_id == DepartmentWorkOrderMovement.id).join(
        DepartmentWorkOrder, DepartmentWorkOrder.id == DepartmentWorkOrderMovement.work_order_id).join(
        ProductionPlan, ProductionPlan.id == DepartmentWorkOrder.production_plan_id).where(or_(
        (DepartmentWorkOrderMovement.document_type == 'piecework') & (DepartmentWorkOrderMovement.worker_id.in_(allowed_workers) if allowed_workers is not None else True),
        DepartmentHandoffTicket.id.in_(select(returns.c.source_ticket_id))))
    statement = dated(order_filter(statement, filters), DepartmentWorkOrderMovement.created_at, filters)
    for records in batches(session, statement, DepartmentWorkOrderMovement.id, DepartmentWorkOrderMovement.created_at):
        yield from grinding_batches(session, records, [], allowed_workers)
    statement = select_current(QcInspection, WarehousePick).join(WarehousePick, WarehousePick.id == QcInspection.source_pick_id).join(
        DepartmentWorkOrder, DepartmentWorkOrder.id == QcInspection.work_order_id).join(
        ProductionPlan, ProductionPlan.id == DepartmentWorkOrder.production_plan_id).where(
        QcInspection.id.in_(select(func.min(returns.c.id)).where(returns.c.source_pick_id.is_not(None)).group_by(returns.c.source_pick_id)))
    statement = dated(order_filter(statement, filters), WarehousePick.created_at, filters)
    for records in batches(session, statement, QcInspection.id, WarehousePick.created_at, read_time=lambda row: row[1].created_at):
        yield from grinding_batches(session, [], records, allowed_workers)
