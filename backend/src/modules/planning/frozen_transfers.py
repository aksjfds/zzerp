"""Warehouse receipt of material issued from a frozen order product."""

from database import SessionLocal
from domain.time import business_iso
from domain.warehouse import material_stock_key
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from modules.errors import DomainError
from modules.organization.read_api import operation_names, is_warehouse
from modules.planning.current_records import require_effective, select_current
from modules.planning.handoff_lifecycle import (
    find_handoff,
    handoff_number,
    receive_handoff,
    require_receivable,
)
from modules.planning.handoffs import order_context
from modules.planning.persistence import (
    DepartmentHandoffTicket,
    DepartmentWorkOrder,
    DepartmentWorkOrderMovement,
    ProductionPlan,
    WarehouseLot,
)
from modules.planning.plan_design import (
    handoff_contexts,
    item_key,
    material_number,
    plan_items,
)
from modules.planning.queries import load_plan
from modules.planning.stock_metadata import stock_metadata
from modules.planning.work_order_access import require_execution_target


def require_warehouse(department_scope):
    require_execution_target(department_scope, 'warehouse')
    if not is_warehouse(department_scope):
        raise DomainError('frozen_transfer_warehouse_only', '仅仓库可以查看和接收冻结转仓单', status_code=403)


def pending_transfers(page, page_size, *, department_scope):
    require_warehouse(department_scope)
    issue = DepartmentWorkOrderMovement
    received = select(WarehouseLot.id).where(WarehouseLot.frozen_issue_id == issue.id,
        WarehouseLot.revoked_at.is_(None)).exists()
    with SessionLocal() as session:
        statement = select_current(issue, DepartmentWorkOrder, ProductionPlan).select_from(issue).join(
            DepartmentWorkOrder, DepartmentWorkOrder.id == issue.work_order_id).join(
            ProductionPlan, ProductionPlan.id == DepartmentWorkOrder.production_plan_id).where(
            issue.freeze_to_warehouse.is_(True), ~received)
        total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
        rows = session.execute(statement.order_by(issue.id.desc()).offset((page - 1) * page_size).limit(page_size)).all()
        keys = {item_key(order) for _, order, _ in rows}
        contexts, items = handoff_contexts(session, keys), plan_items(session, keys)
        names = operation_names(session)
        numbers = dict(session.execute(select_current(DepartmentHandoffTicket.issue_movement_id, DepartmentHandoffTicket.id)
            .where(DepartmentHandoffTicket.issue_movement_id.in_({movement.id for movement, _, _ in rows}))).all())
        return [{
            'id': movement.id, 'ticket_no': handoff_number(numbers[movement.id]), 'plan_no': plan.plan_no,
            'product': f'{items[item_key(order)].factory_code} · {items[item_key(order)].product_name}',
            'version_value': items[item_key(order)].version_value,
            'material_no': material_number(contexts[item_key(order)], movement.output_material_node_id or order.material_node_id),
            'material': contexts[item_key(order)]['materials'][movement.output_material_node_id or order.material_node_id],
            'source_department': names[movement.source_department_code or contexts[item_key(order)]['departments'][order.department_node_id]]
                + ('QC' if contexts[item_key(order)]['departments'][order.department_node_id] == 'qc' else ''),
            'processing_status': movement.processing_status,
            'quantity': movement.quantity, 'created_at': business_iso(movement.created_at), 'note': movement.note,
        } for movement, order, plan in rows], total


def receive_frozen_transfer(issue_id, payload, *, department_scope, actor_user_id):
    require_warehouse(department_scope)
    try:
        with SessionLocal.begin() as session:
            issue = session.get(DepartmentWorkOrderMovement, issue_id)
            if issue is None or not issue.freeze_to_warehouse:
                raise DomainError('frozen_transfer_missing', '冻结转仓单不存在', status_code=404)
            order = session.get(DepartmentWorkOrder, issue.work_order_id)
            load_plan(session, order.production_plan_id, for_update=True)
            session.refresh(issue)
            require_effective(issue)
            previous = session.scalar(select(WarehouseLot).where(WarehouseLot.request_id == payload.request_id))
            if previous is not None:
                require_effective(previous)
                if (previous.frozen_issue_id, previous.quantity, previous.actor_user_id, previous.note) != (
                    issue.id, payload.quantity, actor_user_id, payload.note
                ):
                    raise DomainError('frozen_transfer_request_conflict', '该提交标识已用于其他入库', status_code=409)
                return {'id': previous.id}
            require_receivable(find_handoff(session, 'issue_movement_id', issue.id))
            if session.scalar(select_current(WarehouseLot.id).where(WarehouseLot.frozen_issue_id == issue.id)) is not None:
                raise DomainError('frozen_transfer_received', '此冻结转仓单已登记到料', status_code=409)
            if payload.quantity > issue.quantity:
                raise DomainError('frozen_transfer_quantity', '到料数量不能超过出料数量', path='quantity')
            if payload.quantity < issue.quantity and not payload.note:
                raise DomainError('partial_receipt_note_required', '到料数量少于票面数量，请填写备注', path='note')
            context, _ = order_context(session, order)
            lot = WarehouseLot(frozen_issue_id=issue.id, warehouse_order_id=order.id, product_id=order.product_id,
                **stock_metadata(session, order, context, material_node_id=issue.output_material_node_id),
                material_label=context['materials'][issue.output_material_node_id] if issue.output_material_node_id else '',
                material_key=material_stock_key(context, issue.output_material_node_id or order.material_node_id), quantity=payload.quantity,
                request_id=payload.request_id, actor_user_id=actor_user_id, note=payload.note,
                source_department_code=issue.source_department_code or context['departments'][order.department_node_id],
                processing_status=issue.processing_status)
            session.add(lot)
            session.flush()
            receive_handoff(session, 'issue_movement_id', issue.id, actor_user_id)
            session.flush()
            return {'id': lot.id}
    except IntegrityError as exc:
        raise DomainError('frozen_transfer_conflict', '转仓入库记录冲突，请刷新后重试', status_code=409) from exc
