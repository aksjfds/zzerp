"""Create and confirm the same handoff document throughout its lifecycle."""

from database import SessionLocal
from domain import permissions as p
from domain.production_operations import allows_department_filter, operating_department, selected_operations
from domain.time import business_iso, utc_now
from domain.warehouse import finished_source_units, handoff_quantity
from schemas.planning import DepartmentMovementCreate
from schemas.quality import QcReworkAction
from sqlalchemy import func, select

from modules.errors import DomainError
from modules.organization.read_api import (
    allows_manual_issue,
    operation_names,
)
from modules.planning.assignment_totals import load_assignment
from modules.planning.current_records import select_current
from modules.planning.workshop_assignments import prepare_assignment_issue
from modules.planning.handoff_access import handoff_side_filter, require_handoff_access
from modules.planning.handoff_lifecycle import handoff_kind, handoff_number
from modules.planning.handoff_reservations import pending_rework_returns
from modules.planning.handoffs import order_context
from modules.planning.issue_limits import plan_output_remaining
from modules.planning.material_movements import (
    record_movement_in_session,
    validate_issue_request,
    validate_movement_shape,
)
from modules.planning.movement_command import MovementCommand
from modules.planning.persistence import (
    DepartmentHandoffTicket,
    DepartmentWorkOrder,
    ProductionPlan,
    QcInspection,
    QcRepairCase,
    WorkshopAssignment,
)
from modules.planning.plan_design import (
    handoff_contexts,
    item_key,
    material_labels,
    material_number,
    task_operation_label,
)
from modules.planning.quality_commands import (
    ensure_rework_sequence,
    record_rework_in_session,
    rework_values,
    rework_worker_name,
    validate_rework_quantity,
)
from modules.planning.queries import load_plan
from modules.planning.warehouse_commands import (
    dispatch_warehouse_in_session,
    validate_dispatch_source,
)
from modules.planning.warehouse_stock import (
    lock_available_lots,
    save_handoff_stock,
    stock_distribution,
)
from modules.planning.work_order_access import (
    load_material_order,
    require_execution_target,
    require_workshop,
    load_scoped_order,
    require_product_unfrozen,
    requires_warehouse_cleanup,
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
        cleanup = requires_warehouse_cleanup(session, order)
        target_id, target_code = (None, 'warehouse') if cleanup else (order.id, 'qc')
        document.payload = document.payload | {'completion_transfer': cleanup}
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
    if plan.status not in {'confirmed', 'completed'}:
        raise DomainError('issue_document_plan_closed', '仅已确认或已完成计划可以办理出料，已完成计划只允许转仓', status_code=409)


def create_movement_handoff_in_session(session, order_id, payload, *, department_scope, actor_user_id):
    payload = MovementCommand.model_validate(payload.model_dump())
    validate_movement_shape(payload)
    if payload.direction != 'issue' or department_scope is None:
        raise DomainError('issue_document_direction', '仅生产部门可创建本部门出料票', status_code=403)
    order = load_material_order(session, order_id, department_scope)
    plan = load_plan(session, order.production_plan_id, for_update=True)
    order = load_material_order(session, order_id, department_scope)
    if payload.assignment_id is not None:
        require_workshop(department_scope, load_assignment(session, payload.assignment_id, order).workshop_code)
    data = {'command': payload.model_dump(mode='json', exclude={'worker_id', 'process_id', 'document_type'})}
    previous = previous_handoff(session, payload.request_id, 'movement', order.id, data, actor_user_id)
    if previous is not None:
        return handoff_summary(previous)
    require_open(plan)
    context, key = order_context(session, order)
    code = context['departments'][order.department_node_id]
    if not allows_manual_issue(code) or code == 'purchase' or (order.plan_quantity == 0 and payload.output_material_node_id is None):
        raise DomainError('issue_document_order', '此工单不提供生产出料，请使用对应库存操作', status_code=409)
    assignment, checked = prepare_assignment_issue(session, order, payload, context, department_scope)
    resolved_source = validate_issue_request(session, order, checked, context, key, code, assignment)
    if resolved_source is not None:
        data['resolved_source_department_code'] = resolved_source
    row = DepartmentHandoffTicket(kind='movement', work_order_id=order.id, department_code=code,
        payload=data, request_id=payload.request_id, actor_user_id=actor_user_id)
    configure_handoff(session, row)
    session.add(row)
    session.flush()
    return handoff_summary(row)


def movement_create_permission(payload: DepartmentMovementCreate, department_scope: str | None) -> str:
    if payload.output_material_node_id:
        return p.COMPONENT_TRANSFER
    if payload.quality_status == 'scrap':
        return p.QC_SCRAP
    if payload.freeze_to_warehouse:
        return p.TRANSFER_CREATE
    if payload.assignment_id is not None:
        return p.GRIND_ISSUE
    return p.QC_GOOD if department_scope == 'qc' else p.HANDOFF_CREATE


def create_movement_handoff(order_id, payload, *, department_scope, actor_user_id, permissions):
    p.require_grant(permissions, movement_create_permission(payload, department_scope))
    with SessionLocal.begin() as session:
        return create_movement_handoff_in_session(session, order_id, payload,
            department_scope=department_scope, actor_user_id=actor_user_id)


def create_warehouse_handoff(order_id, payload, *, department_scope, actor_user_id):
    if department_scope != 'warehouse':
        raise DomainError('issue_document_warehouse', '仅仓库可以创建库存出料票', status_code=403)
    require_execution_target(department_scope, 'warehouse')
    with SessionLocal.begin() as session:
        return create_warehouse_handoff_in_session(session, order_id, payload, actor_user_id=actor_user_id)


def create_warehouse_handoff_in_session(session, order_id, payload, *, actor_user_id, purchase_dispatch=None, grouped_lots=None, purchase_issue=False):
    target = load_scoped_order(session, order_id, None)
    plan = load_plan(session, target.production_plan_id, for_update=True)
    target = load_scoped_order(session, order_id, None)
    data = {'target_order_id': target.id, 'command': payload.model_dump(mode='json')}
    if purchase_dispatch is not None:
        data['purchase_dispatch'] = purchase_dispatch
    previous = previous_handoff(session, payload.request_id, 'warehouse', payload.warehouse_order_id, data, actor_user_id)
    if previous is not None:
        return handoff_summary(previous)
    require_open(plan)
    require_product_unfrozen(session, target)
    grouped_allocation = None if grouped_lots is None else stock_distribution(grouped_lots, payload.quantity)
    source, context = validate_dispatch_source(session, target, payload,
        selected_lots=None if grouped_allocation is None else [lot for lot, _ in grouped_allocation])
    if context['departments'][source.department_node_id] == 'purchase' and payload.quantity > plan_output_remaining(session, source, 'purchase'):
        raise DomainError('plan_output_exceeded', '外购工单累计出料不能超过计划数', status_code=409)
    allocated = grouped_allocation
    if allocated is None:
        lots = lock_available_lots(session, source.product_id, payload.material_key, frozen_lot_id=payload.frozen_lot_id)
        allocated = stock_distribution(lots, payload.quantity)
    row = DepartmentHandoffTicket(kind='warehouse', work_order_id=source.id,
        department_code='purchase' if purchase_issue else 'warehouse',
        payload=data, request_id=payload.request_id, actor_user_id=actor_user_id)
    configure_handoff(session, row)
    session.add(row)
    session.flush()
    save_handoff_stock(session, row, allocated)
    return handoff_summary(row)


def create_rework_handoff(ticket_id, payload, *, department_scope, actor_user_id):
    if payload.action != 'return' or department_scope is None:
        raise DomainError('issue_document_rework', '请选择返修回交操作')
    with SessionLocal.begin() as session:
        ticket = session.get(QcRepairCase, ticket_id)
        inspection = session.scalar(select_current(QcInspection).where(QcInspection.id == ticket.inspection_id)) if ticket else None
        if inspection is None or operating_department(inspection.repair_department_code) != department_scope:
            raise DomainError('issue_document_rework_scope', '返修票不属于本部门', status_code=403)
        require_execution_target(department_scope, inspection.repair_department_code)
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
        ensure_rework_sequence(session, ticket_id, 'return')
        values = rework_values(payload)
        rework_worker_name(session, payload, inspection, department_scope)
        validate_rework_quantity(session, ticket_id, inspection.rework_quantity, payload, values['quantity'])
        if pending_rework_returns(session, {ticket_id}):
            raise DomainError('rework_return_draft_exists', '此返修票已有待确认回交单，请到物料交接确认或取消', status_code=409)
        row = DepartmentHandoffTicket(kind='rework', work_order_id=order.id, department_code=inspection.repair_department_code,
            payload=data, request_id=payload.request_id, actor_user_id=actor_user_id)
        configure_handoff(session, row)
        session.add(row)
        session.flush()
        return handoff_summary(row)


def confirmation_permission(row):
    if row.kind == 'rework':
        return p.REPAIR_CONFIRM
    command = row.payload['command']
    if command.get('quality_status') == 'scrap':
        return p.QC_SCRAP_CONFIRM
    if command.get('freeze_to_warehouse') or command.get('output_material_node_id'):
        return p.TRANSFER_CONFIRM
    return p.HANDOFF_CONFIRM


def act_on_handoff(draft_id, payload, *, confirm, department_scope, actor_user_id, permissions):
    from modules.planning.sales_dispatch import act_on_sales_dispatch

    with SessionLocal() as session:
        kind = session.scalar(select(DepartmentHandoffTicket.kind).where(DepartmentHandoffTicket.id == draft_id))
    if kind == 'sales':
        p.require_grant(permissions, p.WAREHOUSE_SALE_CONFIRM if confirm else p.WAREHOUSE_SALE_CANCEL)
        return act_on_sales_dispatch(draft_id, payload, confirm=confirm, department_scope=department_scope, actor_user_id=actor_user_id)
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
            raise DomainError('issue_document_missing', '出料票已随计划变更失效，请刷新', status_code=404)
        if department_scope is None or operating_department(row.department_code) != department_scope:
            raise DomainError('issue_document_scope', '只能操作本部门出料票', status_code=403)
        require_handoff_access(session, row, department_scope, sender_only=True)
        p.require_grant(permissions, confirmation_permission(row) if confirm else p.HANDOFF_CANCEL)
        if (confirm and row.status in {'confirmed', 'received'}) or (not confirm and row.status == 'cancelled'):
            return handoff_summary(row)
        if row.status != 'pending' or row.revision != payload.expected_revision:
            raise DomainError('issue_document_changed', '票据已变化，请刷新后重试', status_code=409)
        if not confirm:
            row.status = 'cancelled'
        else:
            require_open(plan)
            if row.kind == 'rework':
                configure_handoff(session, row)
            command = row.payload['command']
            if row.kind == 'movement':
                result = record_movement_in_session(session, row.work_order_id, DepartmentMovementCreate.model_validate(command),
                    department_scope=department_scope, actor_user_id=actor_user_id, permissions=permissions)
                row.issue_movement_id = result['id']
            elif row.kind == 'warehouse':
                result = dispatch_warehouse_in_session(session, row, department_scope=department_scope, actor_user_id=actor_user_id)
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
    if not allows_department_filter(department_scope, department_code):
        raise DomainError('issue_document_scope', '只能查看本部门出料票', status_code=403)
    scope = department_scope or department_code
    with SessionLocal() as session:
        statement = select(DepartmentHandoffTicket, DepartmentWorkOrder, ProductionPlan).select_from(DepartmentHandoffTicket).join(
            DepartmentWorkOrder, DepartmentWorkOrder.id == DepartmentHandoffTicket.work_order_id).join(
            ProductionPlan, ProductionPlan.id == DepartmentWorkOrder.production_plan_id).where(DepartmentHandoffTicket.status == 'pending')
        if scope:
            statement = statement.where(DepartmentHandoffTicket.department_code.in_(selected_operations(scope)))
        statement = statement.where(handoff_side_filter(department_scope, incoming=False))
        total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
        rows = session.execute(statement.order_by(DepartmentHandoffTicket.id.desc()).offset((page - 1) * page_size).limit(page_size)).all()
        return serialize_pending_handoffs(session, rows), total


def serialize_pending_handoffs(session, rows):
    labels = material_labels(session, {order.id for _, order, _ in rows})
    names = operation_names(session)
    contexts = handoff_contexts(session, {item_key(order) for _, order, _ in rows})
    assignment_ids = {document.payload['command'].get('assignment_id') for document, _, _ in rows} - {None}
    assignments = {row.id: row for row in session.scalars(select(WorkshopAssignment).where(WorkshopAssignment.id.in_(assignment_ids)))} if assignment_ids else {}
    target_ids = {document.target_work_order_id for document, _, _ in rows} - {None}
    targets = {row.id: row for row in session.scalars(select(DepartmentWorkOrder).where(DepartmentWorkOrder.id.in_(target_ids)))} if target_ids else {}
    data = []
    for document, order, plan in rows:
        command = document.payload['command']
        kind = handoff_kind(document)
        target_label = {'component': '半成品仓', 'frozen': '半成品仓', 'scrap': '报废仓', 'terminal': '终端出料'}.get(
            kind, names.get(document.target_department_code, '终端出料'))
        context = contexts[item_key(order)]
        if document.target_work_order_id is not None:
            target_label = task_operation_label(context, targets[document.target_work_order_id])
        assignment = assignments.get(command.get('assignment_id'))
        piecework = assignment if document.department_code == 'grinding' and document.target_department_code == 'qc' else None
        material = labels[order.id]
        if command.get('output_material_node_id'):
            material = material | {'material_no': material_number(context, command['output_material_node_id']),
                                   'material_name': context['materials'][command['output_material_node_id']]}
        finished = document.target_department_code == 'finished'
        if finished:
            material = material | {'material_no': material['factory_code'], 'material_name': '成品'}
        data.append(handoff_summary(document) | material | {
            'kind': kind, 'action': 'confirm', 'source_record_id': None,
            'receipt_id': None, 'outsource_available_quantity': None, 'outsource_pending_return': False,
            'can_receive': False, 'is_finished': finished, 'received_quantity': '0',
            'document_type': 'piecework' if piecework else 'normal',
            'worker_name': piecework.worker_name if piecework else '',
            'piecework_process': piecework.process_name if piecework else '',
            'plan_no': plan.plan_no, 'plan_status': plan.status,
            'department_code': document.department_code,
            'source_department': task_operation_label(context, order) if document.kind == 'movement' else names[document.department_code],
            'target_department': target_label,
            'target_operation_code': document.target_department_code,
            'target_work_order_id': document.target_work_order_id,
            'quantity': document.quantity, 'note': command.get('note', ''), 'created_at': business_iso(document.created_at)})
    return data
