"""Independent departmental receipts/issues and immutable movement history."""

from database import SessionLocal
from domain import permissions as p
from domain.time import BUSINESS_TIMEZONE
from domain.warehouse import finished_source_units, handoff_quantity, material_stock_key
from query_filters import time_ordering
from schemas.planning import DepartmentMovementCreate
from sqlalchemy import func, or_, select

from modules.errors import DomainError
from modules.identity.read_api import usernames_by_ids
from modules.organization.read_api import (
    allows_manual_issue,
    allows_receipts,
    allows_warehouse_receipts,
    operation_names,
    requires_inspection,
)
from modules.planning.assignment_totals import load_assignment, remaining_quantity
from modules.planning.current_records import require_effective, select_current
from modules.planning.execution_history import plans_with_execution_history
from modules.planning.workshop_assignments import prepare_assignment_issue
from modules.planning.handoff_lifecycle import (
    find_handoff,
    receive_handoff,
    require_receivable,
)
from modules.planning.handoffs import order_context, ticket_number
from modules.planning.issue_limits import (
    available_components,
    available_issue_quantity,
    plan_output_remaining,
    qc_issue_quantity,
    require_component_material,
)
from modules.planning.movement_command import MovementCommand
from modules.planning.persistence import (
    DepartmentHandoffTicket,
    DepartmentMovementReceiptLink,
    DepartmentWorkOrder,
    DepartmentWorkOrderMovement,
    WorkshopAssignment,
    ProductionPlan,
    ProductionPlanItem,
    WarehousePick,
)
from modules.planning.plan_design import (
    handoff_contexts,
    item_key,
    material_number,
    plan_items,
    route_key,
    route_references,
)
from modules.planning.purchase_totals import purchase_received_totals
from modules.planning.quality_stock import quality_stock_by_source
from modules.planning.queries import load_plan
from modules.planning.warehouse_stock import (
    allocate_lots,
    create_scrap_lot,
    create_warehouse_lot,
    lock_available_lots,
)
from domain.production_scope import workshop_scope
from modules.planning.work_order_access import load_material_order, load_scoped_order, require_workshop


def ensure_plan_without_movements(session, plan_id: int) -> None:
    if plans_with_execution_history(session, {plan_id}):
        raise DomainError("plan_has_material_movements", "计划已开始生产，存在派工、采购、到料、出料、质检或仓库出料历史，不能撤回确认、重建或删除工单", status_code=409)


def movement_totals(session, orders, contexts) -> dict[int, tuple[str, str]]:
    if not orders:
        return {}
    order_ids = {order.id for order in orders}
    grouped = session.execute(select_current(DepartmentWorkOrderMovement.work_order_id,
        DepartmentWorkOrderMovement.direction, DepartmentWorkOrderMovement.input_material_node_id,
        func.sum(DepartmentWorkOrderMovement.quantity)).where(DepartmentWorkOrderMovement.work_order_id.in_(order_ids), DepartmentWorkOrderMovement.output_material_node_id.is_(None))
        .group_by(DepartmentWorkOrderMovement.work_order_id, DepartmentWorkOrderMovement.direction,
                  DepartmentWorkOrderMovement.input_material_node_id))
    receipts, issues = {}, {}
    for order_id, direction, material, quantity in grouped:
        if direction == "issue":
            issues[order_id] = str(int(quantity))
        else:
            receipts.setdefault(order_id, {})[material] = str(int(quantity))
    purchased = purchase_received_totals(session, order_ids)
    for order in orders:
        if order.id in purchased:
            parts = receipts.setdefault(order.id, {})
            parts[order.material_node_id] = str(int(parts.get(order.material_node_id, '0')) + purchased[order.id])
    result = {}
    for order in orders:
        parts = receipts.get(order.id, {})
        context = contexts[item_key(order)]
        if context['departments'][order.department_node_id] == 'finished':
            received = str(sum(int(value) for value in parts.values()))
        elif set(parts) <= {order.material_node_id}:
            received = parts.get(order.material_node_id, "0")
        else:
            received = "；".join(f"{context['materials'][key]} {value}" for key, value in sorted(parts.items()))
        result[order.id] = (received, issues.get(order.id, "0"))
    return result


def serialize_movements(session, movements) -> list[dict]:
    if not movements:
        return []
    names = usernames_by_ids(session, {row.actor_user_id for row in movements})
    ids = {row.id for row in movements}
    tickets = list(session.scalars(select(DepartmentHandoffTicket).where(or_(
        DepartmentHandoffTicket.issue_movement_id.in_(ids),
        DepartmentHandoffTicket.warehouse_pick_id.in_({row.warehouse_pick_id for row in movements if row.warehouse_pick_id is not None}),
        DepartmentHandoffTicket.id.in_({row.ticket_id for row in movements if row.ticket_id is not None})))))
    by_issue = {row.issue_movement_id: row for row in tickets}
    by_ticket = {row.id: row for row in tickets}
    by_pick = {row.warehouse_pick_id: row for row in tickets if row.warehouse_pick_id is not None}
    links = {}
    for issue_id, receipt_id in session.execute(select_current(DepartmentMovementReceiptLink.issue_movement_id,
        DepartmentMovementReceiptLink.receipt_movement_id).where(DepartmentMovementReceiptLink.issue_movement_id.in_(ids))):
        links.setdefault(issue_id, []).append(receipt_id)
    issues = {row.id: row for row in movements if row.direction == "issue"}
    missing_issues = {ticket.issue_movement_id for ticket in tickets} - issues.keys()
    if missing_issues:
        issues.update({row.id: row for row in session.scalars(select(DepartmentWorkOrderMovement)
            .where(DepartmentWorkOrderMovement.id.in_(missing_issues)))})
    pick_ids = {row.warehouse_pick_id for row in movements if row.warehouse_pick_id is not None}
    picks = {pick.id: pick for pick in session.scalars(select(WarehousePick).where(
        WarehousePick.id.in_(pick_ids)))} if pick_ids else {}
    order_ids = ({pick.route_warehouse_order_id for pick in picks.values()} | {m.work_order_id for m in movements} | {m.work_order_id for m in issues.values()}
                 | {ticket.target_work_order_id for ticket in tickets})
    orders = {row.id: row for row in session.scalars(select_current(DepartmentWorkOrder)
        .where(DepartmentWorkOrder.id.in_(order_ids)))}
    references = route_references(session, route_keys={route_key(order) for order in orders.values()})
    departments = operation_names(session)
    order_departments = {}
    for order in orders.values():
        reference = references.get(route_key(order))
        if reference is None:
            raise DomainError("department_work_order_route_missing", "流水关联工单的计划执行路线不存在", status_code=409)
        order_departments[order.id] = departments[reference.department_code]
    contexts = handoff_contexts(session, {item_key(order) for order in orders.values()})
    items = plan_items(session, {item_key(order) for order in orders.values()})
    assignments = {row.id: row for row in session.scalars(select(WorkshopAssignment).where(
        WorkshopAssignment.id.in_({row.assignment_id for row in movements if row.assignment_id is not None})))}
    result = []
    for row in movements:
        order = orders[row.work_order_id]
        ticket = by_issue.get(row.id) if row.direction == "issue" else by_ticket.get(row.ticket_id)
        material = row.input_material_node_id if row.direction == "receipt" else row.output_material_node_id or order.material_node_id
        source_id = issues[ticket.issue_movement_id].work_order_id if ticket and ticket.issue_movement_id is not None else None
        target_id = ticket.target_work_order_id if ticket else None
        if row.warehouse_pick_id is not None:
            source_id = picks[row.warehouse_pick_id].route_warehouse_order_id
        if row.direction == "receipt":
            target_id = order.id
        else:
            source_id = order.id
        finished = target_id is not None and references[route_key(orders[target_id])].department_code == 'finished'
        item = items[item_key(order)]
        result.append({
            'version_value': item.version_value, 'assignment_id': row.assignment_id,
            'assignment_worker_name': assignments[row.assignment_id].worker_name if row.assignment_id is not None else '',
            'assignment_process_name': assignments[row.assignment_id].process_name if row.assignment_id is not None else '',
            'quality_status': row.quality_status, 'is_finished': finished, 'display_quantity': ticket.quantity if row.direction == 'issue' and ticket else row.quantity,
            "id": row.id, "direction": row.direction, "quantity": row.quantity,
            "processing_status": row.processing_status, "source_department_code": row.source_department_code,
            "freeze_to_warehouse": row.freeze_to_warehouse,
            "note": row.note, "request_id": row.request_id, "actor_username": names[row.actor_user_id],
            "worker_id": row.worker_id, "process_id": row.process_id, "document_type": row.document_type, "worker_name": row.worker_name, 'piecework_process': row.piecework_process,
            "created_at": row.created_at.astimezone(BUSINESS_TIMEZONE).strftime("%Y-%m-%d %H:%M:%S"),
            "receipt_source": row.receipt_source, "ticket_id": row.ticket_id,
            "warehouse_pick_id": row.warehouse_pick_id,
            "input_material_node_id": row.input_material_node_id,
            "output_material_node_id": row.output_material_node_id,
            "target_work_order_id": ticket.target_work_order_id if row.direction == "issue" and ticket else None,
            "receipt_movement_ids": sorted(links.get(row.id, [])),
            "ticket_no": ticket_number(ticket.id) if ticket else ticket_number(by_pick[row.warehouse_pick_id].id) if row.warehouse_pick_id is not None else None,
            "material_no": item.factory_code if finished else material_number(contexts[item_key(order)], material),
            "material_name": '成品' if finished else contexts[item_key(order)]["materials"][material],
            "source_department": departments['warehouse'] if row.warehouse_pick_id is not None
            else order_departments[source_id] if source_id is not None else None,
            "target_department": '仓库部 · 半成品仓' if row.freeze_to_warehouse else '报废仓' if row.quality_status == 'scrap' else order_departments[target_id] if target_id is not None else None,
        })
    return result


def validate_movement_shape(payload):
    if payload.output_material_node_id is not None and (
        payload.direction != 'issue' or not payload.freeze_to_warehouse
        or payload.assignment_id is not None or payload.source_department_code is not None
        or payload.quality_status != 'good' or payload.document_type != 'normal'
    ):
        raise DomainError('component_transfer_only', '组成配件只能通过冻结转仓出到半成品仓')
    if payload.freeze_to_warehouse and (
        payload.direction != 'issue' or payload.target_work_order_id is not None
        or payload.quality_status != 'good' or payload.document_type != 'normal' or not payload.processing_status
    ):
        raise DomainError('frozen_issue_invalid', '冻结转仓必须填写加工状态，只能以普通单将可用物料出至半成品仓')
    if (payload.processing_status is not None or payload.source_department_code is not None) and (
        payload.direction != 'issue' or payload.quality_status == 'scrap'
    ):
        raise DomainError('movement_processing_invalid', '只有半成品转仓出料可以填写加工状态及来源')
    if payload.quality_status == 'scrap' and (payload.direction != 'issue' or payload.target_work_order_id is not None or payload.document_type != 'normal'):
        raise DomainError('scrap_issue_invalid', '报废料只能直接出到报废仓，不能选择生产下游或计件单')
    if payload.document_type == 'piecework' and (payload.direction != 'issue' or payload.worker_id is None):
        raise DomainError('piecework_worker_required', '请选择磨房计件工人', path='worker_id')
    if payload.document_type == 'normal' and (payload.worker_id is not None or payload.process_id is not None):
        raise DomainError('normal_worker_invalid', '普通单不能选择计件工人或工艺', path='worker_id')
    if payload.direction == "issue":
        valid = (payload.receipt_source is None and payload.ticket_id is None
                 and payload.warehouse_pick_id is None and payload.input_material_node_id is None)
    else:
        valid = (payload.target_work_order_id is None and payload.input_material_node_id is None and (
            payload.receipt_source == "ticket" and payload.ticket_id is not None and payload.warehouse_pick_id is None
            or payload.receipt_source == "warehouse" and payload.warehouse_pick_id is not None and payload.ticket_id is None))
    if not valid:
        raise DomainError("movement_source_invalid", "到料必须引用有效交接票，出料不能填写到料字段")


def resolve_receipt_input(session, order, payload, context, key):
    if payload.receipt_source == 'warehouse':
        return resolve_warehouse_receipt_input(session, order, payload, context, key)
    ticket = session.scalar(select_current(DepartmentHandoffTicket).where(DepartmentHandoffTicket.id == payload.ticket_id).with_for_update())
    if ticket is None or ticket.target_work_order_id != order.id or ticket.kind != 'movement':
        raise DomainError("handoff_ticket_denied", "交接票不存在或不是发给此工单", status_code=403)
    require_receivable(ticket)
    received = session.scalar(select_current(DepartmentWorkOrderMovement.id)
        .where(DepartmentWorkOrderMovement.ticket_id == ticket.id).limit(1))
    if received is not None:
        raise DomainError("handoff_ticket_already_received", "此交接票已登记到料，不能再次登记", status_code=409)
    issue = session.scalar(select_current(DepartmentWorkOrderMovement).where(DepartmentWorkOrderMovement.id == ticket.issue_movement_id))
    if payload.quantity < ticket.quantity and not payload.note.strip():
        raise DomainError("partial_receipt_note_required", "登记到料数量小于交接票数量，必须填写备注", path="note")
    source = session.get(DepartmentWorkOrder, issue.work_order_id)
    source_key = (source.material_node_id, source.department_node_id)
    if (source.production_plan_id != order.production_plan_id or source.plan_item_id != order.plan_item_id
        or key not in context["routes"].successors.get(source_key, frozenset())):
        raise DomainError("handoff_route_invalid", "交接票来源与当前直接路线不匹配", status_code=409)
    if payload.quantity > ticket.quantity:
        raise DomainError("handoff_receipt_exceeds_issue", "交接到料不能超过上游出料数量", status_code=409)
    return source.material_node_id


def resolve_warehouse_receipt_input(session, order, payload, context, key):
    pick = session.scalar(select_current(WarehousePick).where(WarehousePick.id == payload.warehouse_pick_id).with_for_update())
    if pick is None or pick.target_order_id != order.id:
        raise DomainError('warehouse_receipt_denied', '仓库交接票不存在或不是发给此工单', status_code=403)
    require_receivable(find_handoff(session, 'warehouse_pick_id', pick.id))
    received = session.scalar(select_current(DepartmentWorkOrderMovement.id).where(DepartmentWorkOrderMovement.warehouse_pick_id == pick.id))
    if received is not None:
        raise DomainError('warehouse_already_received', '此仓库交接票已登记到料，不能再次登记', status_code=409)
    if payload.quantity > pick.handoff_quantity:
        raise DomainError('warehouse_receipt_exceeded', '到料数量不能超过仓库交接票数量', path='quantity')
    if payload.quantity < pick.handoff_quantity and not payload.note.strip():
        raise DomainError('warehouse_receipt_note', '到料数量小于仓库交接票数量，必须填写备注', path='note')
    source = session.get(DepartmentWorkOrder, pick.route_warehouse_order_id)
    if ((source.production_plan_id, source.plan_item_id) != item_key(order)
        or (key != (source.material_node_id, source.department_node_id)
            and key not in context['routes'].successors.get((source.material_node_id, source.department_node_id), frozenset()))):
        raise DomainError('warehouse_receipt_route', '仓库交接票来源与此工单直接路线不匹配', status_code=409)
    return source.material_node_id


def validate_issue_destination(session, order, payload, context, key, department_scope, assignment=None):
    if payload.output_material_node_id is not None:
        require_component_material(order, context, payload.output_material_node_id)
        available = available_components(session, order, context, exclude_request_id=payload.request_id).get(payload.output_material_node_id, 0)
        if payload.quantity > available:
            raise DomainError('component_transfer_quantity', f'配件转仓不能超过可用数量 {available}', path='quantity')
        return
    if payload.quality_status == 'scrap':
        if department_scope != 'qc':
            raise DomainError('scrap_issue_denied', '仅QC可以登记报废出料', status_code=403)
        if payload.quantity > qc_issue_quantity(session, order.id, 'scrap', exclude_request_id=payload.request_id):
            raise DomainError('qc_scrap_exceeded', '报废出料不能超过尚未出料的报废数量', path='quantity')
        return
    available = available_issue_quantity(session, order, context, department_scope, exclude_request_id=payload.request_id)
    if assignment is not None:
        remaining = remaining_quantity(session, assignment, exclude_request_id=payload.request_id)
        if payload.quantity > remaining:
            raise DomainError('assignment_issue_exceeded', '出料不能超过派工剩余领料数量', path='quantity')
        available += remaining
    if requires_inspection(department_scope) and payload.quantity > available:
        raise DomainError("qc_good_exceeded", "合格出料不能超过尚未出料的合格数量", path="quantity")
    if department_scope == 'outsource' and payload.quantity > available:
        raise DomainError('outsource_return_required',
            f'请先登记厂商回料，本次出料不能超过已回料可用数量 {max(available, 0)}', path='quantity')
    if available is not None and payload.quantity > available:
        raise DomainError("issue_quantity_exceeded",
            f"本次出料不能超过可出料数量 {max(available, 0)}", path="quantity")
    if payload.freeze_to_warehouse:
        return
    destinations = context["routes"].successors[key]
    target = session.get(DepartmentWorkOrder, payload.target_work_order_id) if payload.target_work_order_id else None
    if destinations:
        if (target is None or target.production_plan_id != order.production_plan_id
            or target.plan_item_id != order.plan_item_id
            or (target.material_node_id,target.department_node_id) not in destinations):
            raise DomainError("handoff_target_invalid", "请选择当前路线的合法下一步工单，不能跳步或跨计划", status_code=409)
    elif payload.target_work_order_id is not None:
        raise DomainError("handoff_terminal_target", "终端出料不能指定内部工单")
    if target is not None and context['departments'][target.department_node_id] == 'finished':
        handoff_quantity(payload.quantity, finished_source_units(context, order.material_node_id))
    if payload.document_type == 'piecework' and (department_scope != 'grinding' or target is None
        or context['departments'][target.department_node_id] != 'qc'):
        raise DomainError('piecework_route_invalid', '仅磨房直接出料至QC允许计件单', status_code=403)



def warehouse_issue_source(session, order, payload, context, department):
    target = session.get(DepartmentWorkOrder, payload.target_work_order_id) if payload.target_work_order_id else None
    warehouse = payload.freeze_to_warehouse or (
        target is not None and context['departments'].get(target.department_node_id) in {'warehouse', 'finished'})
    if not warehouse and department != 'qc':
        if payload.processing_status is not None or payload.source_department_code is not None:
            raise DomainError('movement_processing_invalid', '只有半成品转仓出料可以填写加工状态及来源')
        return None
    if department != 'qc':
        if not payload.processing_status:
            raise DomainError('warehouse_processing_required', '请填写加工状态', path='processing_status')
        if payload.source_department_code is not None:
            raise DomainError('warehouse_source_override', '来源部门由系统确定')
        return None
    if warehouse and not payload.processing_status:
        raise DomainError('warehouse_processing_required', '请填写加工状态', path='processing_status')
    sources = quality_stock_by_source(session, order.id, exclude_request_id=payload.request_id)
    code = payload.source_department_code or (next(iter(sources)) if len(sources) == 1 else None)
    if code is None or payload.quantity > sources.get(code, 0):
        raise DomainError('warehouse_quality_source_quantity', '请选择实际来料部门，并输入不超过该来源可追溯余量的数量',
                          path='source_department_code', status_code=409)
    return code


def validate_issue_request(session, order, payload, context, key, department, assignment):
    item = session.get(ProductionPlanItem, item_key(order))
    plan = session.get(ProductionPlan, order.production_plan_id)
    target = session.get(DepartmentWorkOrder, payload.target_work_order_id) if payload.target_work_order_id else None
    warehouse_target = target is not None and context['departments'][target.department_node_id] in {'warehouse', 'finished'}
    if plan.status == 'completed' and payload.quality_status == 'good' and not (payload.freeze_to_warehouse or warehouse_target):
        raise DomainError('completed_plan_warehouse_only', '计划已完成，物料只能转入仓库', status_code=409)
    requires_frozen_transfer = item.freeze_note is not None and payload.quality_status == 'good'
    if plan.status != 'completed' and requires_frozen_transfer != payload.freeze_to_warehouse:
        raise DomainError('product_freeze_changed', '产品冻结状态已变化，请重新创建出料单', status_code=409)
    cleanup = payload.freeze_to_warehouse or (plan.status == 'completed' and warehouse_target)
    if payload.quality_status == 'good' and payload.output_material_node_id is None and not cleanup:
        remaining = plan_output_remaining(session, order, department, exclude_request_id=payload.request_id)
        if payload.quantity > remaining:
            raise DomainError('plan_output_exceeded', f'累计出料和待确认票不能超过计划数，本次最多 {remaining}', path='quantity', status_code=409)
    validate_issue_destination(session, order, payload, context, key, department, assignment)
    return warehouse_issue_source(session, order, payload, context, department) if payload.quality_status == 'good' else None


def record_movement(order_id: int, payload: DepartmentMovementCreate, *, department_scope: str | None, actor_user_id: int, permissions):
    if payload.direction == 'issue':
        raise DomainError('issue_confirmation_required', '出料请先创建交接票，再在物料交接中确认', status_code=409)
    if department_scope is None:
        raise DomainError("department_operator_required", "仅所属生产部门账号可登记到料和出料", status_code=403)
    payload = MovementCommand.model_validate(payload.model_dump())
    validate_movement_shape(payload)
    with SessionLocal.begin() as session:
        return record_movement_in_session(session, order_id, payload, department_scope=department_scope, actor_user_id=actor_user_id,
                                          permissions=permissions)


def record_movement_in_session(session, order_id, payload, *, department_scope, actor_user_id, permissions):
    payload = MovementCommand.model_validate(payload.model_dump())
    validate_movement_shape(payload)
    load_order = load_material_order if payload.direction == 'issue' else load_scoped_order
    order = load_order(session, order_id, department_scope)
    plan = load_plan(session, order.production_plan_id, for_update=True)
    order = load_order(session, order_id, department_scope)
    context, key = order_context(session, order)
    logical_department = context['departments'][order.department_node_id]
    if payload.direction == 'receipt':
        p.require_grant(permissions, p.WAREHOUSE_FINISHED_RECEIVE if logical_department == 'finished' else p.HANDOFF_RECEIVE)
    if logical_department in {'purchase', 'finished'} and department_scope != 'warehouse':
        raise DomainError('purchase_operator_denied', '外购及成品入库由仓库负责操作', status_code=403)
    if payload.direction == 'issue' and logical_department == 'finished':
        raise DomainError('finished_receipt_only', '成品入库节点只接收成品', status_code=403)
    if payload.direction == 'issue' and logical_department == 'purchase':
        raise DomainError('purchase_warehouse_issue_required', '采购库存请从仓库库存创建出料交接票', status_code=409)
    if payload.direction == 'issue' and not allows_manual_issue(logical_department):
        raise DomainError('warehouse_manual_issue_disabled', '请在仓库库存卡片使用出料操作', status_code=403)
    assignment, payload = prepare_assignment_issue(session, order, payload, context, department_scope)
    previous = session.scalar(select(DepartmentWorkOrderMovement).where(
        DepartmentWorkOrderMovement.work_order_id == order.id,
        DepartmentWorkOrderMovement.request_id == payload.request_id,
    ))
    if previous is not None:
        require_effective(previous)
        actual = serialize_movements(session, [previous])[0]
        expected = payload.model_dump()
        if payload.source_department_code is None:
            expected["source_department_code"] = actual["source_department_code"]
        if payload.receipt_source in {"ticket", "warehouse"}:
            expected["input_material_node_id"] = actual["input_material_node_id"]
        if previous.actor_user_id != actor_user_id or any(actual[key] != value for key,value in expected.items()):
            raise DomainError("movement_request_conflict", "该提交标识已用于其他登记，请重新打开录入窗口", status_code=409)
        return actual
    if plan.status not in {"confirmed", "completed"}:
        raise DomainError("plan_not_open_for_movements", "仅已确认计划的工单允许登记到料和出料", status_code=409)
    if payload.direction == 'issue' and order.plan_quantity == 0 and payload.output_material_node_id is None:
        raise DomainError('work_order_stock_covered', '此工序的生产需求已由库存覆盖，无需再生产出料', status_code=409)
    input_material = None
    processing_source = None
    if payload.direction == "receipt":
        allowed = allows_warehouse_receipts(logical_department) if payload.receipt_source == 'warehouse' else allows_receipts(logical_department)
        if not allowed:
            raise DomainError("department_receipt_disabled", "此部门不允许普通到料，QC请登记质检", status_code=403)
        input_material = resolve_receipt_input(session, order, payload, context, key)
    else:
        processing_source = validate_issue_request(session, order, payload, context, key, logical_department, assignment)
    worker_name, process_name = '', ''
    if payload.document_type == 'piecework':
        worker_name = assignment.worker_name
        process_name = assignment.process_name
    lots = None
    if payload.direction == 'issue' and logical_department == 'purchase':
        lots = lock_available_lots(session, order.product_id, material_stock_key(context, order.material_node_id),
            purchase_work_order_id=order.id)
        if sum(available for _, available in lots) < payload.quantity:
            raise DomainError('warehouse_stock_insufficient', '库存不足，请刷新后重试', status_code=409)
    movement = DepartmentWorkOrderMovement(work_order_id=order.id, assignment_id=payload.assignment_id, worker_id=payload.worker_id, process_id=payload.process_id, direction=payload.direction,
        document_type=payload.document_type, worker_name=worker_name, piecework_process=process_name,
        quality_status=payload.quality_status, quantity=payload.quantity, note=payload.note, request_id=payload.request_id, actor_user_id=actor_user_id,
        processing_status=payload.processing_status, source_department_code=processing_source,
        freeze_to_warehouse=payload.freeze_to_warehouse,
        output_material_node_id=payload.output_material_node_id,
        receipt_source=payload.receipt_source, ticket_id=payload.ticket_id,
        warehouse_pick_id=payload.warehouse_pick_id, input_material_node_id=input_material)
    session.add(movement)
    session.flush()
    if lots is not None:
        allocate_lots(session, movement, lots, issue=True)
    if payload.quality_status == 'scrap':
        create_scrap_lot(session, order, movement, context)
    if payload.direction == 'receipt' and logical_department in {'warehouse', 'finished'}:
        create_warehouse_lot(session, order, movement, context)
    if payload.direction == 'receipt':
        reference, source_id = ('id', payload.ticket_id) if payload.ticket_id is not None else ('warehouse_pick_id', payload.warehouse_pick_id)
        receive_handoff(session, reference, source_id, actor_user_id)
        session.flush()
    return serialize_movements(session, [movement])[0]


def list_movements(order_id: int, page: int, page_size: int, *, department_scope: str | None,
                   input_material_node_id: str | None = None, assignment_id: int | None = None, table_filters=None):
    with SessionLocal() as session:
        order = load_material_order(session, order_id, department_scope)
        if assignment_id is not None and input_material_node_id is not None:
            raise DomainError('assignment_component_filter', '派工流水不能同时筛选配件到料')
        condition = DepartmentWorkOrderMovement.work_order_id == order_id
        shops = workshop_scope(department_scope)
        if shops is not None:
            condition &= (DepartmentWorkOrderMovement.assignment_id.is_(None) | DepartmentWorkOrderMovement.assignment_id.in_(
                select(WorkshopAssignment.id).where(WorkshopAssignment.workshop_code.in_(shops))))
        if assignment_id is not None:
            assignment = load_assignment(session, assignment_id, order)
            require_workshop(department_scope, assignment.workshop_code)
            condition = condition & (DepartmentWorkOrderMovement.assignment_id == assignment_id)
        if input_material_node_id is not None:
            context, _ = order_context(session, order)
            if input_material_node_id not in context["receipt_materials"][order.material_node_id]:
                raise DomainError("receipt_material_invalid", "配件不属于此工单", status_code=403)
            condition = condition & (DepartmentWorkOrderMovement.direction == "receipt") & (
                DepartmentWorkOrderMovement.input_material_node_id == input_material_node_id)
        total = session.scalar(select_current(func.count()).select_from(DepartmentWorkOrderMovement).where(condition)) or 0
        movements = list(session.scalars(select_current(DepartmentWorkOrderMovement).where(condition)
            .order_by(*time_ordering(table_filters, {'created_at': DepartmentWorkOrderMovement.created_at}, (func.date_trunc('second', DepartmentWorkOrderMovement.created_at).asc(), DepartmentWorkOrderMovement.id.asc())))
            .offset((page - 1) * page_size).limit(page_size)))
        return serialize_movements(session, movements), total
