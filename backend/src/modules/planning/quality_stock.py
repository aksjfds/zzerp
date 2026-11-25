"""Proven good stock by original QC sender."""

from collections import defaultdict

from sqlalchemy import func

from modules.planning.current_records import select_current
from modules.planning.handoff_reservations import pending_movements
from modules.planning.persistence import DepartmentWorkOrderMovement, QcInspection
from modules.planning.quality_origin import batch_origin


def quality_stock_by_source(session, order_id, *, exclude_request_id=None):
    good = defaultdict(int)
    inspections = session.scalars(select_current(QcInspection).where(
        QcInspection.work_order_id == order_id, QcInspection.good_quantity > 0))
    for row in inspections:
        if row.source_ticket_id is not None:
            origin = batch_origin(session, 'handoff', row.source_ticket_id)
        elif row.source_pick_id is not None:
            origin = batch_origin(session, 'warehouse', row.source_pick_id)
        else:
            origin = batch_origin(session, 'return', row.source_return_id)
        good[origin['department_code']] += row.good_quantity
    if not good:
        return {}

    movement = DepartmentWorkOrderMovement
    issued = dict(session.execute(select_current(movement.source_department_code, func.sum(movement.quantity))
        .where(movement.work_order_id == order_id, movement.direction == 'issue', movement.quality_status == 'good')
        .group_by(movement.source_department_code)).all())
    pooled = issued.get(None, 0)
    for document in pending_movements(session, {order_id}, exclude_request_id=exclude_request_id):
        command = document.payload['command']
        if command.get('quality_status', 'good') != 'good':
            continue
        source = document.payload.get('resolved_source_department_code') or command.get('source_department_code')
        quantity = document.quantity * document.source_units_per_item
        if source is None:
            pooled += quantity
        else:
            issued[source] = issued.get(source, 0) + quantity
    # Unattributed consumption cannot establish which sender still has stock.
    return {code: remaining for code, count in good.items()
            if (remaining := count - issued.get(code, 0) - pooled) > 0}
