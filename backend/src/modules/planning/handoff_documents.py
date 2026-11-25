"""Create and confirm the same handoff document throughout its lifecycle."""

from uuid import uuid4

from database import SessionLocal
from domain.time import business_iso, utc_now
from domain.warehouse import finished_source_units, handoff_quantity
from schemas.planning import DepartmentMovementCreate
from schemas.quality import QcReworkAction
from schemas.warehouse import WarehouseDispatchCreate
from sqlalchemy import func, select

from modules.errors import DomainError
from modules.organization.read_api import (
    allows_manual_issue,
    department_names,
    operating_department,
)
from modules.planning.current_records import select_current
from modules.planning.grinding_assignments import prepare_assignment_issue
from modules.planning.handoff_lifecycle import handoff_kind, handoff_number
from modules.planning.handoffs import order_context
from modules.planning.material_movements import (
    record_movement_in_session,
    validate_issue_request,
    validate_movement_shape,
)
from modules.planning.persistence import (
    DepartmentHandoffTicket,
    DepartmentWorkOrder,
    PlanMaterialStockAllocation,
    ProductionPlan,
    QcInspection,
    QcRepairCase,
    WarehouseLot,
)
from modules.planning.quality_commands import (
    ensure_rework_sequence,
    record_rework_in_session,
    rework_values,
    validate_rework_quantity,
)
from modules.planning.queries import load_plan
from modules.planning.snapshots import material_labels
from modules.planning.warehouse_commands import (
    dispatch_warehouse_in_session,
    validate_dispatch_source,
)
from modules.planning.warehouse_dispatch_queries import assigned_quantity
from modules.planning.work_order_access import (
    load_material_order,
    load_scoped_order,
    require_product_unfrozen,
)


def handoff_summary(row):
    return {'id': row.id, 'ticket_no': handoff_number(row.id), 'status': row.status, 'revision': row.revision}


def configure_handoff(session, document):
    command = document.payload['command']
    order = session.get(DepartmentWorkOrder, document.work_order_id)
    context, _ = order_context(session, order)
    target_id = document.payload.get('target_order_id') if document.kind == 'warehouse' else command.get('target_work_order_id')
    target = session.get(DepartmentWorkOrder, target_id) if target_id else None
    target_code = context['departments'][target.department_node_id] if target else None
    if document.kind == 'rework':
        target_id, target_code = order.id, 'qc'
    elif command.get('freeze_to_warehouse') or command.get('quality_status') == 'scrap':
        target_id, target_code = None, 'warehouse'
    quantity = (command.get('repaired_quantity', 0) + command.get('unrepaired_quantity', 0)
        if document.kind == 'rework' else command['quantity'])
    factor = finished_source_units(context, order.material_node_id) if target_code == 'finished' else 1
    document.target_work_order_id, document.target_department_code = target_id, target_code
    document.quantity, document.source_units_per_item = handoff_quantity(quantity, factor), factor


def previous_handoff(session, request_id, kind, order_id, payload, actor_id):
    row = session.scalar(select(DepartmentHandoffTicket).where(DepartmentHandoffTicket.request_id == request_id))
    if row is None:
        return None
    stored = {key: row.payload[key] for key in payload if key in row.payload}
    if (row.kind, row.work_order_id, stored, row.actor_user_id) != (kind, order_id, payload, actor_id):
        raise DomainError('issue_document_request_conflict', '提交标识已用于另一张出料票', status_code=409)
    if row.status == 'cancelled':
        raise DomainError('issue_document_cancelled', '该票已取消，请重新创建', status_code=409)
    return row


def require_open(plan):
    if plan.status != 'confirmed':
        raise DomainError('issue_document_plan_closed', '仅已确认订单可以创建或确认出料票', status_code=409)


def create_movement_handoff_in_session(session, order_id, payload, *, department_scope, actor_user_id):
    validate_movement_shape(payload)
    if payload.direction != 'issue' or department_scope is None:
        raise DomainError('issue_document_direction', '仅生产部门可创建本部门出料票', status_code=403)
    order = load_material_order(session, order_id, department_scope)
    plan = load_plan(session, order.production_plan_id, for_update=True)
    order = load_material_order(session, order_id, department_scope)
    data = {'command': payload.model_dump(mode='json')}
    previous = previous_handoff(session, payload.request_id, 'movement', order.id, data, actor_user_id)
    if previous is not None:
        return handoff_summary(previous)
    require_open(plan)
    context, key = order_context(session, order)
    code = context['departments'][order.department_node_id]
    if not allows_manual_issue(code) or code == 'purchase' or order.task_quantity == 0:
        raise DomainError('issue_document_order', '此工单不提供生产出料，请使用对应库存操作', status_code=409)
    assignment, checked = prepare_assignment_issue(session, order, payload, context)
    resolved_source = validate_issue_request(session, order, checked, context, key, code, assignment)
    if resolved_source is not None:
        data['resolved_source_department_code'] = resolved_source
    row = DepartmentHandoffTicket(kind='movement', work_order_id=order.id, department_code=department_scope,
        payload=data, request_id=payload.request_id, actor_user_id=actor_user_id)
    configure_handoff(session, row)
    session.add(row)
    session.flush()
    return handoff_summary(row)


def create_movement_handoff(order_id, payload, *, department_scope, actor_user_id):
    with SessionLocal.begin() as session:
        return create_movement_handoff_in_session(session, order_id, payload,
            department_scope=department_scope, actor_user_id=actor_user_id)


def create_warehouse_handoff(order_id, payload, *, department_scope, actor_user_id):
    if department_scope != 'warehouse':
        raise DomainError('issue_document_warehouse', '仅仓库可以创建库存出料票', status_code=403)
    with SessionLocal.begin() as session:
        target = load_scoped_order(session, order_id, None)
        plan = load_plan(session, target.production_plan_id, for_update=True)
        target = load_scoped_order(session, order_id, None)
        data = {'target_order_id': target.id, 'command': payload.model_dump(mode='json')}
        previous = previous_handoff(session, payload.request_id, 'warehouse', payload.warehouse_order_id, data, actor_user_id)
        if previous is not None:
            return handoff_summary(previous)
        require_open(plan)
        require_product_unfrozen(session, target)
        source, _ = validate_dispatch_source(session, target, payload)
        allocation = session.get(PlanMaterialStockAllocation, payload.material_assignment_id)
        if payload.quantity > assigned_quantity(session, allocation):
            raise DomainError('stock_assignment_exceeded', '票面数量超过剩余划拨数量', status_code=409)
        row = session.scalar(select(DepartmentHandoffTicket).where(DepartmentHandoffTicket.material_assignment_id == allocation.id,
            DepartmentHandoffTicket.status == 'pending').with_for_update())
        if row is None:
            row = DepartmentHandoffTicket(kind='warehouse', work_order_id=source.id, department_code='warehouse',
                material_assignment_id=allocation.id, payload=data, request_id=payload.request_id, actor_user_id=actor_user_id)
        else:
            data['command']['request_id'] = str(row.request_id)
            if row.payload != data:
                row.payload = data
                row.revision += 1
        configure_handoff(session, row)
        if row.id is None:
            session.add(row)
        session.flush()
        return handoff_summary(row)


def sync_warehouse_handoffs(session, plan_id, *, actor_user_id):
    allocations = list(session.scalars(select(PlanMaterialStockAllocation).where(
        PlanMaterialStockAllocation.production_plan_id == plan_id).order_by(PlanMaterialStockAllocation.id)))
    for allocation in allocations:
        row = session.scalar(select(DepartmentHandoffTicket).where(DepartmentHandoffTicket.material_assignment_id == allocation.id,
            DepartmentHandoffTicket.status == 'pending').with_for_update())
        remaining = assigned_quantity(session, allocation)
        if remaining <= 0:
            if row is not None:
                row.status = 'cancelled'
                row.revision += 1
            continue
        lot = session.get(WarehouseLot, allocation.lot_id)
        request_id = row.request_id if row is not None else uuid4()
        command = WarehouseDispatchCreate(material_assignment_id=allocation.id, product_id=allocation.product_id,
            material_key=lot.material_key, warehouse_order_id=allocation.source_work_order_id,
            frozen_lot_id=lot.id, quantity=remaining, note='', request_id=request_id)
        data = {'target_order_id': allocation.target_work_order_id, 'command': command.model_dump(mode='json')}
        if row is None:
            document = DepartmentHandoffTicket(kind='warehouse', work_order_id=allocation.source_work_order_id,
                department_code='warehouse', material_assignment_id=allocation.id, payload=data,
                request_id=request_id, actor_user_id=actor_user_id)
            configure_handoff(session, document)
            session.add(document)
        elif row.payload['target_order_id'] != allocation.target_work_order_id or row.work_order_id != allocation.source_work_order_id:
            row.work_order_id = allocation.source_work_order_id
            row.payload = data
            row.revision += 1
        elif row.payload['command']['quantity'] != remaining:
            row.payload = {'target_order_id': row.payload['target_order_id'],
                'command': row.payload['command'] | {'quantity': remaining}}
            row.revision += 1
        if row is not None:
            configure_handoff(session, row)
    session.flush()


def create_rework_handoff(ticket_id, payload, *, department_scope, actor_user_id):
    if payload.action != 'return' or department_scope is None:
        raise DomainError('issue_document_rework', '请选择返修回交操作')
    with SessionLocal.begin() as session:
        ticket = session.get(QcRepairCase, ticket_id)
        inspection = session.scalar(select_current(QcInspection).where(QcInspection.id == ticket.inspection_id)) if ticket else None
        if inspection is None or operating_department(inspection.repair_department_code) != department_scope:
            raise DomainError('issue_document_rework_scope', '返修票不属于本部门', status_code=403)
        order = session.get(DepartmentWorkOrder, inspection.work_order_id)
        require_open(load_plan(session, order.production_plan_id, for_update=True))
        inspection = session.scalar(select_current(QcInspection).where(QcInspection.id == ticket.inspection_id)
            .execution_options(populate_existing=True))
        if inspection is None:
            raise DomainError('qc_inspection_revoked', '原质检已撤回，不能创建返修回交票', status_code=409)
        data = {'ticket_id': ticket_id, 'command': payload.model_dump(mode='json')}
        previous = previous_handoff(session, payload.request_id, 'rework', order.id, data, actor_user_id)
        if previous is not None:
            return handoff_summary(previous)
        require_product_unfrozen(session, order)
        ensure_rework_sequence(session, ticket_id, 'return')
        values = rework_values(payload)
        validate_rework_quantity(session, ticket_id, inspection.rework_quantity, payload, values['quantity'])
        duplicate = session.scalar(select(DepartmentHandoffTicket.id).where(DepartmentHandoffTicket.kind == 'rework',
            DepartmentHandoffTicket.status == 'pending', DepartmentHandoffTicket.department_code == department_scope,
            DepartmentHandoffTicket.payload['ticket_id'].as_integer() == ticket_id).limit(1))
        if duplicate is not None:
            raise DomainError('rework_return_draft_exists', '此返修票已有待确认回交单，请到物料交接确认或取消', status_code=409)
        row = DepartmentHandoffTicket(kind='rework', work_order_id=order.id, department_code=department_scope,
            payload=data, request_id=payload.request_id, actor_user_id=actor_user_id)
        configure_handoff(session, row)
        session.add(row)
        session.flush()
        return handoff_summary(row)


def act_on_handoff(draft_id, payload, *, confirm, department_scope, actor_user_id):
    with SessionLocal.begin() as session:
        seed = session.execute(select(DepartmentHandoffTicket, DepartmentWorkOrder.production_plan_id)
            .join(DepartmentWorkOrder, DepartmentWorkOrder.id == DepartmentHandoffTicket.work_order_id)
            .where(DepartmentHandoffTicket.id == draft_id)).first()
        if seed is None:
            raise DomainError('issue_document_missing', '出料票不存在', status_code=404)
        row, plan_id = seed
        plan = load_plan(session, plan_id, for_update=True)
        row = session.scalar(select(DepartmentHandoffTicket).where(DepartmentHandoffTicket.id == draft_id).with_for_update()
            .execution_options(populate_existing=True))
        if row is None:
            raise DomainError('issue_document_missing', '出料票已随订单变更失效，请刷新', status_code=404)
        if department_scope is None or row.department_code != department_scope:
            raise DomainError('issue_document_scope', '只能操作本部门出料票', status_code=403)
        if (confirm and row.status in {'confirmed', 'received'}) or (not confirm and row.status == 'cancelled'):
            return handoff_summary(row)
        if row.status != 'pending' or row.revision != payload.expected_revision:
            raise DomainError('issue_document_changed', '票据已变化，请刷新后重试', status_code=409)
        if not confirm:
            row.status = 'cancelled'
        else:
            require_open(plan)
            command = row.payload['command']
            if row.kind == 'movement':
                result = record_movement_in_session(session, row.work_order_id, DepartmentMovementCreate.model_validate(command),
                    department_scope=department_scope, actor_user_id=actor_user_id)
                row.issue_movement_id = result['id']
            elif row.kind == 'warehouse':
                result = dispatch_warehouse_in_session(session, row.payload['target_order_id'],
                    WarehouseDispatchCreate.model_validate(command), department_scope=department_scope, actor_user_id=actor_user_id)
                row.warehouse_pick_id = result['id']
            else:
                result = record_rework_in_session(session, row.payload['ticket_id'], QcReworkAction.model_validate(command),
                    department_scope=department_scope, actor_user_id=actor_user_id)
                row.rework_event_id = result['id']
            row.status, row.confirmed_at, row.confirmed_by = 'confirmed', utc_now(), actor_user_id
            if row.kind == 'movement' and (row.target_department_code is None or command.get('quality_status') == 'scrap'):
                row.status = 'received'
                row.received_at, row.received_by = row.confirmed_at, actor_user_id
        row.revision += 1
        session.flush()
        return handoff_summary(row)


def list_pending_handoffs(page, page_size, *, department_scope, department_code=None):
    if department_scope is not None and department_code not in {None, department_scope}:
        raise DomainError('issue_document_scope', '只能查看本部门出料票', status_code=403)
    scope = department_scope or department_code
    with SessionLocal() as session:
        statement = select(DepartmentHandoffTicket, DepartmentWorkOrder, ProductionPlan).select_from(DepartmentHandoffTicket).join(
            DepartmentWorkOrder, DepartmentWorkOrder.id == DepartmentHandoffTicket.work_order_id).join(
            ProductionPlan, ProductionPlan.id == DepartmentWorkOrder.production_plan_id).where(DepartmentHandoffTicket.status == 'pending')
        if scope:
            statement = statement.where(DepartmentHandoffTicket.department_code == scope)
        total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
        rows = session.execute(statement.order_by(DepartmentHandoffTicket.id.desc()).offset((page - 1) * page_size).limit(page_size)).all()
        return serialize_pending_handoffs(session, rows), total


def serialize_pending_handoffs(session, rows):
    labels = material_labels(session, {order.id for _, order, _ in rows})
    names = department_names(session)
    data = []
    for document, order, plan in rows:
        command = document.payload['command']
        kind = handoff_kind(document)
        target_label = {'frozen': '半成品仓', 'scrap': '报废仓', 'terminal': '终端出料'}.get(
            kind, names.get(document.target_department_code, '终端出料'))
        if document.target_work_order_id is not None:
            context, _ = order_context(session, order)
            target = session.get(DepartmentWorkOrder, document.target_work_order_id)
            occurrence = context['department_occurrences'][(target.material_node_id, target.department_node_id)]
            if occurrence > 1:
                target_label += f' · 第{occurrence}次'
        material = labels[order.id]
        finished = document.target_department_code == 'finished'
        if finished:
            material = material | {'material_no': material['factory_code'], 'material_name': '成品'}
        data.append(handoff_summary(document) | material | {
            'kind': kind, 'action': 'confirm', 'source_record_id': None,
            'receipt_id': None, 'outsource_available_quantity': None, 'outsource_pending_return': False,
            'can_receive': False, 'is_finished': finished, 'received_quantity': '0',
            'document_type': command.get('document_type', 'normal'),
            'worker_name': '', 'piecework_process': '',
            'order_no': plan.order_no, 'plan_status': plan.status,
            'department_code': document.department_code,
            'source_department': names[document.department_code], 'target_department': target_label,
            'target_work_order_id': document.target_work_order_id,
            'quantity': document.quantity, 'note': command.get('note', ''), 'created_at': business_iso(document.created_at)})
    return data
