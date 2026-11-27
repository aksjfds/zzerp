"""Lifecycle of one shared handoff identity; material facts stay append-only."""

from domain.time import utc_now
from sqlalchemy import select

from modules.errors import DomainError
from modules.planning.persistence import DepartmentHandoffTicket, QcRepairCase


def handoff_number(document_id):
    return f'JT-{document_id:08d}'


def handoff_kind(document):
    if document.kind != 'movement':
        return {'warehouse': 'warehouse', 'rework': 'return', 'repair': 'rework'}[document.kind]
    command = document.payload['command']
    if command.get('output_material_node_id'):
        return 'component'
    if command.get('freeze_to_warehouse'):
        return 'frozen'
    if command.get('quality_status') == 'scrap':
        return 'scrap'
    return 'normal' if document.target_work_order_id is not None else 'terminal'


def find_handoff(session, reference, reference_id, *, lock=True):
    statement = select(DepartmentHandoffTicket).where(getattr(DepartmentHandoffTicket, reference) == reference_id)
    if lock:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    document = session.scalar(statement)
    if document is None:
        raise DomainError('handoff_missing', '交接单不存在，请刷新', status_code=404)
    return document


def require_receivable(document):
    if document.status != 'confirmed':
        raise DomainError('handoff_not_receivable', '交接单尚未确认、已接收或已失效，请刷新', status_code=409)


def receive_handoff(session, reference, reference_id, actor_user_id):
    document = find_handoff(session, reference, reference_id)
    require_receivable(document)
    document.status = 'received'
    document.received_at, document.received_by = utc_now(), actor_user_id
    document.revision += 1


def restore_receipt(session, reference, reference_id):
    document = find_handoff(session, reference, reference_id)
    if document.status != 'received':
        raise DomainError('handoff_receipt_state', '交接单接收状态与流水不一致，无法撤回', status_code=409)
    document.status = 'confirmed'
    document.received_at, document.received_by = None, None
    document.revision += 1


def revoke_handoff(session, reference, reference_id):
    document = find_handoff(session, reference, reference_id)
    document.status = 'revoked'
    document.received_at, document.received_by = None, None
    document.revision += 1


def revoke_handoff_operation(session, kind, row):
    if kind == 'cleanup_receipt':
        restore_receipt(session, 'id', row.cleanup_handoff_id)
    elif kind == 'qc_receipt':
        restore_receipt(session, 'id', row.handoff_id)
    elif kind == 'movement':
        if row.direction == 'issue':
            revoke_handoff(session, 'issue_movement_id', row.id)
        elif row.ticket_id is not None:
            restore_receipt(session, 'id', row.ticket_id)
        else:
            restore_receipt(session, 'warehouse_pick_id', row.warehouse_pick_id)
    elif kind == 'warehouse':
        revoke_handoff(session, 'warehouse_pick_id', row.id)
    elif kind == 'inspection':
        case_id = session.scalar(select(QcRepairCase.id).where(QcRepairCase.inspection_id == row.id))
        if case_id is not None:
            revoke_handoff(session, 'repair_case_id', case_id)
    elif kind == 'rework':
        if row.action == 'receive':
            restore_receipt(session, 'repair_case_id', row.ticket_id)
        else:
            revoke_handoff(session, 'rework_event_id', row.id)
    elif kind == 'frozen_receipt':
        restore_receipt(session, 'issue_movement_id', row.frozen_issue_id)


