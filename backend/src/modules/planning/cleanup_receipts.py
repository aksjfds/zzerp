"""Receive completed-plan repair material into stock using the same handoff."""
from database import SessionLocal
from domain.warehouse import material_stock_key
from sqlalchemy import select

from modules.errors import DomainError
from modules.organization.read_api import operation_names
from modules.planning.current_records import require_effective, select_current
from modules.planning.handoff_lifecycle import (
    find_handoff,
    receive_handoff,
    require_receivable,
)
from modules.planning.handoffs import order_context
from modules.planning.persistence import (
    DepartmentWorkOrder,
    QcInspection,
    QcRepairCase,
    QcReworkEvent,
    WarehouseLot,
)
from modules.planning.queries import load_plan
from modules.planning.stock_metadata import stock_metadata
from modules.planning.work_order_access import require_execution_target


def receive_cleanup(document_id, payload, *, department_scope, actor_user_id):
    require_execution_target(department_scope, 'warehouse')
    if department_scope != 'warehouse':
        raise DomainError('cleanup_scope', '仅仓库可以接收冻结或完成计划的返修物料', status_code=403)
    with SessionLocal.begin() as session:
        seed = find_handoff(session, 'id', document_id, lock=False)
        if seed.kind not in {'repair', 'rework'} or seed.target_department_code != 'warehouse' or not seed.payload.get('completion_transfer'):
            raise DomainError('cleanup_document', '此票不是清理转仓交接票', status_code=409)
        order = session.get(DepartmentWorkOrder, seed.work_order_id)
        load_plan(session, order.production_plan_id, for_update=True)
        document = find_handoff(session, 'id', document_id)
        if document.kind not in {'repair', 'rework'} or document.target_department_code != 'warehouse' or not document.payload.get('completion_transfer'):
            raise DomainError('cleanup_document', '此票不是清理转仓交接票', status_code=409)
        previous = session.scalar(select(WarehouseLot).where(WarehouseLot.request_id == payload.request_id))
        if previous is not None:
            require_effective(previous)
            if (previous.cleanup_handoff_id, previous.quantity, previous.actor_user_id, previous.note) != (
                document.id, payload.quantity, actor_user_id, payload.note):
                raise DomainError('cleanup_retry', '此提交标识已用于其他入库', status_code=409)
            return {'id': previous.id}
        require_receivable(document)
        if payload.quantity > document.quantity or (payload.quantity < document.quantity and not payload.note.strip()):
            raise DomainError('cleanup_quantity', '实收不能超过票面，少收必须填写备注', status_code=409)
        if session.scalar(select_current(WarehouseLot.id).where(WarehouseLot.cleanup_handoff_id == document.id)) is not None:
            raise DomainError('cleanup_received', '此票已入库', status_code=409)
        context, _ = order_context(session, order)
        metadata = stock_metadata(session, order, context)
        if document.kind == 'repair':
            case = session.get(QcRepairCase, document.repair_case_id)
            inspection = session.get(QcInspection, case.inspection_id)
            source = session.get(DepartmentWorkOrder, inspection.work_order_id)
            code = 'qc'
            if inspection.source_ticket_id is not None:
                upstream = find_handoff(session, 'id', inspection.source_ticket_id, lock=False)
                code = upstream.department_code
            elif inspection.source_pick_id is not None:
                code = 'warehouse'
            elif inspection.source_return_id is not None:
                returned = session.get(QcReworkEvent, inspection.source_return_id)
                parent = session.get(QcRepairCase, returned.ticket_id)
                code = session.get(QcInspection, parent.inspection_id).repair_department_code
            processing = '待返修（计划冻结或完成）'
        else:
            event = session.get(QcReworkEvent, document.rework_event_id)
            case = session.get(QcRepairCase, event.ticket_id)
            inspection = session.get(QcInspection, case.inspection_id)
            source = session.get(DepartmentWorkOrder, inspection.work_order_id)
            code = inspection.repair_department_code
            processing = f'返修回料：修好{event.repaired_quantity}，未修好{event.unrepaired_quantity}'
            matches = [key for key in context['routes'].successors if context['departments'][key[1]] == code
                       and key[0] == source.material_node_id]
            metadata['completed_department_node_id'] = matches[0][1] if len(matches) == 1 else f'cleanup:{document.id}'
            metadata['completed_department_code'] = code
        names = operation_names(session)
        lot = WarehouseLot(cleanup_handoff_id=document.id, warehouse_order_id=order.id, product_id=order.product_id,
            **metadata, stock_location='transit', material_key=material_stock_key(context, source.material_node_id),
            quantity=payload.quantity, request_id=payload.request_id, actor_user_id=actor_user_id, note=payload.note,
            source_department_code=code, processing_status=processing, product_label='', material_label=context['materials'][source.material_node_id])
        session.add(lot)
        session.flush()
        receive_handoff(session, 'id', document.id, actor_user_id)
        return {'id': lot.id, 'source_department': names[code]}
