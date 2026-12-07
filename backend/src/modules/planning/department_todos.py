"""Live obligations derived from frozen holdings and pending sales handoffs."""

from database import SessionLocal
from domain.production_operations import selected_operations
from domain.production_scope import execution_scope
from domain.time import business_iso
from query_filters import time_ordering
from sqlalchemy import func, select

from modules.errors import DomainError
from modules.planning.current_records import select_current
from modules.planning.handoff_access import handoff_side_filter
from modules.planning.handoff_reservations import pending_rework_returns
from modules.planning.material_balances import held_components
from modules.planning.persistence import (
    DepartmentHandoffTicket,
    DepartmentWorkOrder,
    DepartmentWorkOrderMovement,
    ProductionPlan,
    ProductionPlanItem,
    QcInspection,
    QcRepairCase,
    QcReworkEvent,
)
from modules.planning.plan_design import (
    handoff_contexts,
    item_key,
    material_labels,
    order_scope_filter,
)
from modules.planning.sales_dispatch import serialize_sales_tickets
from modules.planning.work_orders import serialize_work_orders

FROZEN_TRANSFER_NOTE = '生产计划已冻结，\n请将物料转到仓库'


def frozen_repair_todos(session, scope):
    targets = execution_scope(scope)
    returned = select_current(QcReworkEvent.id).where(QcReworkEvent.ticket_id == QcRepairCase.id,
        QcReworkEvent.action == 'return').correlate(QcRepairCase).exists()
    rows = session.execute(select_current(QcReworkEvent, QcRepairCase, DepartmentWorkOrder, ProductionPlan).select_from(QcReworkEvent)
        .join(QcRepairCase, QcRepairCase.id == QcReworkEvent.ticket_id).join(QcInspection, QcInspection.id == QcRepairCase.inspection_id)
        .join(DepartmentWorkOrder, DepartmentWorkOrder.id == QcInspection.work_order_id)
        .join(ProductionPlan, ProductionPlan.id == DepartmentWorkOrder.production_plan_id)
        .join(ProductionPlanItem, (ProductionPlanItem.production_plan_id == DepartmentWorkOrder.production_plan_id)
            & (ProductionPlanItem.plan_item_id == DepartmentWorkOrder.plan_item_id)).where(
            QcReworkEvent.action == 'receive', QcInspection.repair_department_code.in_(selected_operations(scope)),
            QcInspection.repair_department_code.in_(targets) if targets is not None else True,
            ProductionPlanItem.freeze_note.is_not(None), ProductionPlan.status.in_(('confirmed', 'completed')), ~returned).order_by(QcReworkEvent.id)).all()
    labels = material_labels(session, {order.id for _, _, order, _ in rows})
    pending = pending_rework_returns(session, {case.id for _, case, _, _ in rows})
    return [{'id': f'repair:{case.id}', 'kind': 'frozen', 'plan_no': plan.plan_no,
        'product': f"{labels[order.id]['factory_code']} · {labels[order.id]['product_name']}",
        'material': labels[order.id]['material_name'], 'material_no': labels[order.id]['material_no'],
        'version_value': labels[order.id]['version_value'], 'quantity': str(event.quantity),
        'note': FROZEN_TRANSFER_NOTE,
        'ticket_no': None, 'created_at': business_iso(plan.updated_at), 'tab': 'handoffs' if case.id in pending else 'materials'}
        for event, case, order, plan in rows]


def department_todos(page, page_size, *, department_scope, table_filters=None):
    if department_scope is None:
        raise DomainError('todo_scope', '请使用所属部门账号查看待办', status_code=403)
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        if department_scope == 'warehouse':
            query = select(DepartmentHandoffTicket).where(DepartmentHandoffTicket.kind == 'sales', DepartmentHandoffTicket.status == 'pending',
                handoff_side_filter(department_scope, incoming=False))
            total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
            tickets = list(session.scalars(query.order_by(*time_ordering(table_filters, {'created_at': DepartmentHandoffTicket.created_at}, (DepartmentHandoffTicket.id,))).offset((page - 1) * page_size).limit(page_size)))
            sales = serialize_sales_tickets(session, [ticket.id for ticket in tickets])
            return [{'id': f"sales:{row['id']}", 'kind': 'sales', 'plan_no': row.get('order_no') or '',
                'product': f"{row['factory_code']} · {row['product_name']}", 'material': '成品', 'version_value': row['version_value'], 'material_no': row['factory_code'],
                'quantity': str(row['quantity']), 'note': row['note'], 'ticket_no': row['ticket_no'],
                'handoff_id': row['id'], 'revision': row['revision'],
                'created_at': row['created_at'], 'tab': 'handoffs'} for row in sorted(sales, key=lambda row: row['id'])], total
        pairs = session.execute(select(DepartmentWorkOrder, ProductionPlan).join(ProductionPlan,
            ProductionPlan.id == DepartmentWorkOrder.production_plan_id).join(ProductionPlanItem,
            (ProductionPlanItem.production_plan_id == DepartmentWorkOrder.production_plan_id)
            & (ProductionPlanItem.plan_item_id == DepartmentWorkOrder.plan_item_id)).where(
            ProductionPlan.status.in_(('confirmed', 'completed')), ProductionPlanItem.freeze_note.is_not(None),
            order_scope_filter(department_scope)).order_by(DepartmentWorkOrder.id)).all()
        repairs = frozen_repair_todos(session, department_scope)
        if not pairs:
            return sorted_todos(repairs, table_filters)[(page - 1) * page_size:page * page_size], len(repairs)
        ids = {order.id for order, _ in pairs}
        movement = DepartmentWorkOrderMovement
        incoming, issued, parts, quality_issued = {}, {}, {}, {}
        for order_id, direction, material, output, quality, quantity in session.execute(select_current(movement.work_order_id,
            movement.direction, movement.input_material_node_id, movement.output_material_node_id, movement.quality_status,
            func.sum(movement.quantity)).where(movement.work_order_id.in_(ids)).group_by(
                movement.work_order_id, movement.direction, movement.input_material_node_id, movement.output_material_node_id, movement.quality_status)):
            if direction == 'receipt':
                incoming.setdefault(order_id, {})[material] = incoming.get(order_id, {}).get(material, 0) + int(quantity)
            elif output is not None:
                parts.setdefault(order_id, {})[output] = parts.get(order_id, {}).get(output, 0) + int(quantity)
            else:
                issued[order_id] = issued.get(order_id, 0) + int(quantity)
                quality_issued[(order_id, quality)] = quality_issued.get((order_id, quality), 0) + int(quantity)
        pending_orders = set(session.scalars(select(DepartmentHandoffTicket.work_order_id).where(
            DepartmentHandoffTicket.work_order_id.in_(ids), DepartmentHandoffTicket.kind == 'movement', DepartmentHandoffTicket.status == 'pending')))
        contexts = handoff_contexts(session, {item_key(order) for order, _ in pairs})
        labels = {row['id']: row for row in serialize_work_orders(session, pairs, include_components=False, include_assignments=False)}
        inspected = dict(session.execute(select_current(QcInspection.work_order_id,
            func.sum(QcInspection.good_quantity + QcInspection.scrap_quantity + QcInspection.rework_quantity + QcInspection.lost_quantity))
            .where(QcInspection.work_order_id.in_(ids)).group_by(QcInspection.work_order_id)).all()) if department_scope == 'qc' else {}
        result = repairs
        for order, plan in pairs:
            label, context = labels[order.id], contexts[item_key(order)]
            if department_scope == 'qc':
                good = max(int(label['good_quantity']) - quality_issued.get((order.id, 'good'), 0), 0)
                scrap = max(int(label['scrap_quantity']) - quality_issued.get((order.id, 'scrap'), 0), 0)
                waiting = max(int(label['received_quantity']) - int(inspected.get(order.id, 0)), 0)
                if not (good or scrap or waiting):
                    continue
                quantity = f'合格 {good} / 报废 {scrap} / 待检 {waiting}'
            else:
                components = held_components(context, order, incoming.get(order.id, {}), issued.get(order.id, 0), parts.get(order.id, {}))
                if not components:
                    continue
                quantity = '、'.join(f"{context['materials'][part]} {count}" for part, count in components.items())
            result.append({'id': f'frozen:{order.id}', 'kind': 'frozen', 'plan_no': plan.plan_no,
                'product': f"{label['factory_code']} · {label['product_name']}",
                'material': label['part_name'], 'material_no': label['part_no'], 'version_value': label['version_value'], 'quantity': quantity,
                'note': FROZEN_TRANSFER_NOTE,
                'ticket_no': None, 'created_at': business_iso(plan.updated_at),
                'tab': 'handoffs' if order.id in pending_orders else 'orders' if department_scope == 'stamp' else 'materials'})
        return sorted_todos(result, table_filters)[(page - 1) * page_size:page * page_size], len(result)


def sorted_todos(rows, filters):
    if not filters or not filters.time_field:
        return rows
    if filters.time_field != 'created_at':
        raise DomainError('todo_sort_invalid', '不支持此时间字段排序', status_code=422)
    return sorted(rows, key=lambda row: row['created_at'], reverse=filters.time_order == 'desc')
