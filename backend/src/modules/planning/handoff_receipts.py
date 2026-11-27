"""Shared receipt results from effective material facts, independent of viewing side."""

from domain.time import business_iso
from sqlalchemy import or_, select, union_all

from modules.identity.read_api import usernames_by_ids
from modules.planning.current_records import select_current
from modules.planning.persistence import (
    DepartmentHandoffTicket,
    DepartmentWorkOrderMovement,
    QcReceipt,
    QcReworkEvent,
    WarehouseLot,
)


def receipt_records():
    document = DepartmentHandoffTicket
    def columns(model):
        return (document.id.label('handoff_id'), model.quantity.label('quantity'), model.note.label('note'),
                model.actor_user_id.label('actor_id'), model.created_at.label('received_at'))
    movement = select_current(*columns(DepartmentWorkOrderMovement)).select_from(DepartmentWorkOrderMovement).join(
        document, or_(document.id == DepartmentWorkOrderMovement.ticket_id,
                      document.warehouse_pick_id == DepartmentWorkOrderMovement.warehouse_pick_id)).where(DepartmentWorkOrderMovement.direction == 'receipt')
    qc = select_current(*columns(QcReceipt)).select_from(QcReceipt).join(document, document.id == QcReceipt.handoff_id)
    repair = select_current(*columns(QcReworkEvent)).select_from(QcReworkEvent).join(
        document, document.repair_case_id == QcReworkEvent.ticket_id).where(QcReworkEvent.action == 'receive')
    warehouse = select_current(*columns(WarehouseLot)).select_from(WarehouseLot).join(document,
        or_(document.id == WarehouseLot.cleanup_handoff_id, document.issue_movement_id == WarehouseLot.frozen_issue_id,
            document.issue_movement_id == WarehouseLot.scrap_issue_id))
    return union_all(movement, qc, repair, warehouse).subquery()


def receipt_summary(quantity, receipt, *, applicable):
    actual = int(receipt.quantity) if receipt is not None and applicable else None
    return {'receipt_applicable': applicable, 'receipt_quantity': actual,
            'difference_quantity': quantity - actual if actual is not None else None}


def enrich_receipts(session, documents):
    if not documents:
        return documents
    ids = {row['id'] for row in documents}
    facts = receipt_records()
    receipts = {row.handoff_id: row for row in session.execute(select_current(facts).where(facts.c.handoff_id.in_(ids)))}
    tickets = {row.id: row for row in session.scalars(select(DepartmentHandoffTicket).where(DepartmentHandoffTicket.id.in_(ids)))}
    users = usernames_by_ids(session, {row.confirmed_by or row.actor_user_id for row in tickets.values()}
        | {row.actor_id for row in receipts.values()})
    result = []
    for row in documents:
        document, receipt = tickets[row['id']], receipts.get(row['id'])
        result.append(row | receipt_summary(row['quantity'], receipt, applicable=row['kind'] not in {'terminal', 'sales'}) | {
            'issued_actor': users[document.confirmed_by or document.actor_user_id],
            'issued_at': business_iso(document.confirmed_at), 'issue_note': row['note'],
            'receipt_actor': users[receipt.actor_id] if receipt else None,
            'receipt_at': business_iso(receipt.received_at) if receipt else None,
            'receipt_note': receipt.note if receipt else None})
    return result
