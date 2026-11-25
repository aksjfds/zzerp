"""Exact unit/kit capacity from immutable movement quantities."""

from domain.warehouse import material_stock_key
from sqlalchemy import func

from modules.errors import DomainError
from modules.organization.read_api import allows_unreceived_issue, requires_inspection
from modules.planning.assignment_totals import reserved_quantities
from modules.planning.current_records import select_current
from modules.planning.handoff_reservations import pending_issue_quantity
from modules.planning.persistence import (
    DepartmentWorkOrderMovement,
    OutsourceDispatch,
    OutsourceReturn,
)
from modules.planning.quality_totals import inspection_totals
from modules.planning.warehouse_stock import pool_quantities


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
    if allows_unreceived_issue(department_code):
        return None
    if department_code == 'purchase':
        key = material_stock_key(context, order.material_node_id)
        return pool_quantities(session, order.product_id, {key}, order.production_plan_id).get(key, 0)
    if department_code == 'outsource':
        rows = session.execute(select_current(DepartmentWorkOrderMovement.input_material_node_id,
            func.sum(OutsourceReturn.quantity)).select_from(OutsourceReturn)
            .join(OutsourceDispatch, OutsourceDispatch.id == OutsourceReturn.dispatch_id)
            .join(DepartmentWorkOrderMovement, DepartmentWorkOrderMovement.id == OutsourceDispatch.receipt_id)
            .where(DepartmentWorkOrderMovement.work_order_id == order.id)
            .group_by(DepartmentWorkOrderMovement.input_material_node_id))
        receipts = {material: int(quantity) for material, quantity in rows}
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
    available -= pending_issue_quantity(session, order.id, unassigned_only=department_code == 'grinding', exclude_request_id=exclude_request_id)
    return available - reserved_quantities(session, {order.id}).get(order.id, 0) if department_code == 'grinding' else available


def qc_issue_quantity(session, order_id, quality_status, *, exclude_request_id=None):
    good, scrap, _, _lost = inspection_totals(session, {order_id}).get(order_id, (0, 0, 0, 0))
    issued = session.scalar(select_current(func.coalesce(func.sum(DepartmentWorkOrderMovement.quantity), 0)).where(
        DepartmentWorkOrderMovement.work_order_id == order_id, DepartmentWorkOrderMovement.direction == 'issue',
        DepartmentWorkOrderMovement.quality_status == quality_status))
    return (scrap if quality_status == 'scrap' else good) - int(issued) - pending_issue_quantity(session, order_id, quality_status=quality_status, exclude_request_id=exclude_request_id)
