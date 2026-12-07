"""Exact unit/kit capacity from immutable movement quantities."""

from domain.production_operations import WORKSHOP_ASSIGNMENT_OPERATIONS
from domain.warehouse import material_stock_key
from sqlalchemy import Numeric, cast, func, select

from modules.errors import DomainError
from modules.organization.read_api import allows_unreceived_issue, requires_inspection
from modules.planning.assignment_totals import reserved_quantities
from modules.planning.current_records import select_current
from modules.planning.handoff_reservations import (
    pending_issue_quantity,
    pending_movements,
)
from modules.planning.material_balances import held_components
from modules.planning.persistence import (
    DepartmentHandoffTicket,
    DepartmentWorkOrderMovement,
    OutsourceDispatch,
    OutsourceReturn,
    WarehousePick,
)
from modules.planning.quality_totals import inspection_totals
from modules.planning.warehouse_stock import purchase_quantities
from modules.planning.work_order_access import requires_warehouse_cleanup


def remaining_issue_quantity(material_id, requirements, receipts, issued):
    return received_kit_quantity(requirements[material_id], requirements, receipts) - issued


def received_kit_quantity(target, requirements, receipts):
    components = {part: 0 for part in target}
    for incoming, quantity in receipts.items():
        if incoming not in requirements or not requirements[incoming].keys() <= target.keys():
            raise DomainError("issue_input_inconsistent", "到料组成与当前工单不一致，请检查工程资料", status_code=409)
        for part, units in requirements[incoming].items():
            components[part] += quantity * units
    return min(components[part] // units for part, units in target.items())


def available_issue_quantity(session, order, context, department_code, *, exclude_request_id=None):
    if department_code in {'assembly', 'laser'} and len(context['requirements'][order.material_node_id]) > 1:
        quantities = available_components(session, order, context, exclude_request_id=exclude_request_id)
        return min(quantities.get(part, 0) // units for part, units in context['requirements'][order.material_node_id].items())
    if allows_unreceived_issue(department_code):
        movement = DepartmentWorkOrderMovement
        issued = session.scalar(select_current(func.coalesce(func.sum(movement.quantity), 0)).where(
            movement.work_order_id == order.id, movement.direction == 'issue'))
        pending = pending_issue_quantity(session, order.id, unassigned_only=True, exclude_request_id=exclude_request_id)
        return order.plan_quantity - int(issued) - pending - reserved_quantities(session, {order.id}).get(order.id, 0)
    if department_code == 'purchase':
        key = material_stock_key(context, order.material_node_id)
        return purchase_quantities(session, order.id, {key}).get(key, 0)
    if department_code == 'outsource':
        rows = session.execute(select_current(DepartmentWorkOrderMovement.input_material_node_id,
            func.sum(OutsourceReturn.quantity)).select_from(OutsourceReturn)
            .join(OutsourceDispatch, OutsourceDispatch.id == OutsourceReturn.dispatch_id)
            .join(DepartmentWorkOrderMovement, DepartmentWorkOrderMovement.id == OutsourceDispatch.receipt_id)
            .where(DepartmentWorkOrderMovement.work_order_id == order.id)
            .group_by(DepartmentWorkOrderMovement.input_material_node_id))
        receipts = {material: int(quantity) for material, quantity in rows}
        if requires_warehouse_cleanup(session, order):
            receipts = dict(session.execute(select_current(DepartmentWorkOrderMovement.input_material_node_id,
                func.sum(DepartmentWorkOrderMovement.quantity)).where(DepartmentWorkOrderMovement.work_order_id == order.id,
                    DepartmentWorkOrderMovement.direction == 'receipt').group_by(DepartmentWorkOrderMovement.input_material_node_id)).all())
            returned = select_current(OutsourceReturn.dispatch_id, func.sum(OutsourceReturn.quantity).label('quantity')).group_by(OutsourceReturn.dispatch_id).subquery()
            outside = session.execute(select_current(DepartmentWorkOrderMovement.input_material_node_id,
                func.sum(OutsourceDispatch.quantity - func.coalesce(returned.c.quantity, 0))).select_from(OutsourceDispatch)
                .join(DepartmentWorkOrderMovement, DepartmentWorkOrderMovement.id == OutsourceDispatch.receipt_id)
                .outerjoin(returned, returned.c.dispatch_id == OutsourceDispatch.id).where(DepartmentWorkOrderMovement.work_order_id == order.id)
                .group_by(DepartmentWorkOrderMovement.input_material_node_id))
            for material, quantity in outside:
                receipts[material] = int(receipts.get(material, 0)) - int(quantity)
        issued = session.scalar(select_current(func.coalesce(func.sum(DepartmentWorkOrderMovement.quantity), 0)).where(
            DepartmentWorkOrderMovement.work_order_id == order.id, DepartmentWorkOrderMovement.direction == 'issue'))
        return remaining_issue_quantity(order.material_node_id, context['requirements'], receipts, int(issued)) - pending_issue_quantity(session, order.id, exclude_request_id=exclude_request_id)
    if requires_inspection(department_code):
        return qc_issue_quantity(session, order.id, 'good', exclude_request_id=exclude_request_id)
    rows = session.execute(select_current(DepartmentWorkOrderMovement.direction,
        DepartmentWorkOrderMovement.input_material_node_id, func.sum(DepartmentWorkOrderMovement.quantity))
        .where(DepartmentWorkOrderMovement.work_order_id == order.id)
        .group_by(DepartmentWorkOrderMovement.direction, DepartmentWorkOrderMovement.input_material_node_id))
    receipts, issued = {}, 0
    for direction, material, quantity in rows:
        if direction == "receipt":
            receipts[material] = int(quantity)
        else:
            issued += int(quantity)
    available = remaining_issue_quantity(order.material_node_id, context["requirements"], receipts, issued)
    supports_assignment = department_code in WORKSHOP_ASSIGNMENT_OPERATIONS
    available -= pending_issue_quantity(session, order.id, unassigned_only=supports_assignment, exclude_request_id=exclude_request_id)
    return available - reserved_quantities(session, {order.id}).get(order.id, 0) if supports_assignment else available


def available_components(session, order, context, *, exclude_request_id=None):
    movement = DepartmentWorkOrderMovement
    receipts, outputs, issued = {}, {}, 0
    for direction, incoming, output, quantity in session.execute(select_current(movement.direction,
        movement.input_material_node_id, movement.output_material_node_id, func.sum(movement.quantity)).where(
        movement.work_order_id == order.id).group_by(movement.direction, movement.input_material_node_id, movement.output_material_node_id)):
        if direction == 'receipt':
            receipts[incoming] = int(quantity)
        elif output is not None:
            outputs[output] = int(quantity)
        else:
            issued += int(quantity)
    pending = pending_movements(session, {order.id}, exclude_request_id=exclude_request_id)
    return components_after_pending(context, order, receipts, issued, outputs, pending)


def components_after_pending(context, order, receipts, issued, outputs, pending):
    outputs = outputs.copy()
    for document in pending:
        command = document.payload['command']
        output = command.get('output_material_node_id')
        quantity = command['quantity']
        if output is not None:
            outputs[output] = outputs.get(output, 0) + quantity
        else:
            issued += quantity
    return held_components(context, order, receipts, issued, outputs)


def require_component_material(order, context, material_id):
    if (context['departments'][order.department_node_id] not in {'assembly', 'laser'}
        or len(context['requirements'][order.material_node_id]) <= 1
        or material_id not in context['requirements'][order.material_node_id]):
        raise DomainError('component_issue_material', '只能转仓当前装配体的组成配件', status_code=409)


def qc_issue_quantity(session, order_id, quality_status, *, exclude_request_id=None):
    good, scrap, _, _lost = inspection_totals(session, {order_id}).get(order_id, (0, 0, 0, 0))
    issued = session.scalar(select_current(func.coalesce(func.sum(DepartmentWorkOrderMovement.quantity), 0)).where(
        DepartmentWorkOrderMovement.work_order_id == order_id, DepartmentWorkOrderMovement.direction == 'issue',
        DepartmentWorkOrderMovement.quality_status == quality_status))
    return (scrap if quality_status == 'scrap' else good) - int(issued) - pending_issue_quantity(session, order_id, quality_status=quality_status, exclude_request_id=exclude_request_id)


def plan_output_remaining(session, order, department, *, exclude_request_id=None):
    movement = DepartmentWorkOrderMovement
    document = DepartmentHandoffTicket
    command = document.payload['command']
    issued = select(func.coalesce(func.sum(movement.quantity), 0)).where(
        movement.work_order_id == order.id, movement.revoked_at.is_(None), movement.direction == 'issue',
        movement.quality_status == 'good', movement.output_material_node_id.is_(None),
        movement.freeze_to_warehouse.is_(False)).scalar_subquery()
    if department == 'purchase':
        issued += select(func.coalesce(func.sum(WarehousePick.quantity), 0)).where(
            WarehousePick.route_warehouse_order_id == order.id, WarehousePick.revoked_at.is_(None)).scalar_subquery()
    pending = select(func.coalesce(func.sum(cast(document.quantity, Numeric) * document.source_units_per_item), 0)).where(
        document.work_order_id == order.id, document.status == 'pending',
        document.kind.in_(('movement', 'warehouse') if department == 'purchase' else ('movement',)),
        func.coalesce(command['quality_status'].as_string(), 'good') != 'scrap',
        func.coalesce(command['output_material_node_id'].as_string(), '') == '',
        func.coalesce(command['freeze_to_warehouse'].as_boolean(), False).is_(False))
    if exclude_request_id is not None:
        pending = pending.where(document.request_id != exclude_request_id)
    used = int(session.scalar(select(issued + pending.scalar_subquery())) or 0)
    return max(order.plan_quantity - used, 0)
