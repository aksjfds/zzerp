from database import SessionLocal
from domain.time import BUSINESS_TIMEZONE, business_iso
from domain.warehouse import material_stock_key
from sqlalchemy import func, tuple_

from modules.errors import DomainError
from modules.identity.read_api import usernames_by_ids
from modules.organization.read_api import (
    allows_pick_history,
    department_names,
    is_warehouse,
)
from modules.planning.current_records import select_current
from modules.planning.handoff_lifecycle import handoff_number
from modules.planning.persistence import (
    DepartmentHandoffTicket,
    DepartmentWorkOrder,
    ProductionPlan,
    WarehouseAllocation,
    WarehouseLot,
    WarehousePick,
)
from modules.planning.snapshots import (
    handoff_contexts,
    item_key,
    material_labels,
    order_department_filter,
    route_key,
    route_references,
)
from modules.planning.warehouse_stock import (
    lot_balances,
    warehouse_source_keys,
)


def department_warehouse_stocks(page, page_size, *, department_scope, department_code=None):
    if department_scope is not None and department_code not in {None, department_scope}:
        raise DomainError('warehouse_stock_department_denied', '不能查看其他部门关联库存', status_code=403)
    scope = department_scope or department_code
    if not scope:
        raise DomainError('warehouse_stock_department_required', '请选择库存查看部门')
    if is_warehouse(scope):
        return warehouse_stocks(page, page_size, department_scope=department_scope)
    with SessionLocal() as session:
        orders = list(session.scalars(select_current(DepartmentWorkOrder).join(
            ProductionPlan, ProductionPlan.id == DepartmentWorkOrder.production_plan_id).where(
            ProductionPlan.status != 'draft', ProductionPlan.confirmed_at.is_not(None), order_department_filter(scope))))
        contexts = handoff_contexts(session, {item_key(order) for order in orders})
        skus = set()
        for order in orders:
            context = contexts[item_key(order)]
            for source in warehouse_source_keys(context, (order.material_node_id, order.department_node_id)):
                skus.add((order.product_id, material_stock_key(context, source[0])))
        if not skus:
            return [], 0
        balances = lot_balances()
        statement = select_current(balances).where(balances.c.available > 0, balances.c.stock_location == 'transit',
            balances.c.frozen_issue_id.is_(None),
            tuple_(balances.c.product_id, balances.c.material_key).in_(skus))
        return stock_page(session, statement, balances, page, page_size)


def warehouse_stocks(page, page_size, *, department_scope):
    if department_scope is not None and not is_warehouse(department_scope):
        raise DomainError('warehouse_stock_scope', '请从本人部门的仓库库存页签查看库存', status_code=403)
    with SessionLocal() as session:
        balances = lot_balances()
        statement = select_current(balances).where(balances.c.available + balances.c.reserved_quantity > 0)
        return stock_page(session, statement, balances, page, page_size)


def stock_page(session, statement, balances, page, page_size):
    total = session.scalar(select_current(func.count()).select_from(statement.subquery())) or 0
    rows = session.execute(statement.order_by(balances.c.arrived_at.desc(), balances.c.lot_id.desc())
                           .offset((page - 1) * page_size).limit(page_size)).all()
    labels = material_labels(session, {row.order_id for row in rows if row.order_id is not None})
    lots = {lot.id: lot for lot in session.scalars(select_current(WarehouseLot).where(WarehouseLot.id.in_({row.lot_id for row in rows})))}
    names = department_names(session)
    return [{'finished_version_value': row.finished_version_value, 'stock_location': row.stock_location, 'id': row.lot_id, 'product_id': row.product_id, 'material_key': row.material_key,
        'frozen_transfer': row.frozen_issue_id is not None,
        'completed_step': {'sequence': lots[row.lot_id].completed_step, 'department': names.get(lots[row.lot_id].completed_department_code, '—')} if lots[row.lot_id].completed_step is not None else None,
        'source_version_value': lots[row.lot_id].source_version_value,
        'source_department': names.get(lots[row.lot_id].source_department_code),
        'processing_status': lots[row.lot_id].processing_status,
        'product': lots[row.lot_id].product_label if row.order_id is None else f"{labels[row.order_id]['factory_code']} · {labels[row.order_id]['product_name']}",
        'material': '成品' if row.stock_location == 'finished' else lots[row.lot_id].material_label if row.order_id is None else f"{labels[row.order_id]['material_no']} · {labels[row.order_id]['material_name']}",
        'available_quantity': str(int(row.available)), 'reserved_quantity': str(int(row.reserved_quantity)),
        'arrival_date': row.arrived_at.astimezone(BUSINESS_TIMEZONE).date().isoformat()} for row in rows], total




def warehouse_picks(page, page_size, *, department_scope, pick_id=None):
    if department_scope is not None and not allows_pick_history(department_scope):
        raise DomainError('warehouse_pick_history_scope', '当前账号不提供领料记录页面', status_code=403)
    with SessionLocal() as session:
        statement = select_current(WarehousePick, DepartmentWorkOrder, ProductionPlan).select_from(WarehousePick)\
            .join(DepartmentWorkOrder, DepartmentWorkOrder.id == WarehousePick.target_order_id)\
            .join(ProductionPlan, ProductionPlan.id == DepartmentWorkOrder.production_plan_id)
        if department_scope is not None and not is_warehouse(department_scope):
            statement = statement.where(order_department_filter(department_scope))
        if pick_id is not None:
            statement = statement.where(WarehousePick.id == pick_id)
        total = session.scalar(select_current(func.count()).select_from(statement.subquery())) or 0
        rows = session.execute(statement.order_by(WarehousePick.id.desc()).offset((page - 1) * page_size).limit(page_size)).all()
        labels = material_labels(session, {pick.route_warehouse_order_id for pick, order, plan in rows})
        refs = route_references(session, route_keys={route_key(order) for pick, order, plan in rows})
        names = department_names(session)
        users = usernames_by_ids(session, {pick.actor_user_id for pick, order, plan in rows})
        sources = pick_sources(session, {pick.id for pick, order, plan in rows})
        numbers = dict(session.execute(select_current(DepartmentHandoffTicket.warehouse_pick_id, DepartmentHandoffTicket.id)
            .where(DepartmentHandoffTicket.warehouse_pick_id.in_({pick.id for pick, _, _ in rows}))).all())
        return [{'id': pick.id, 'ticket_no': handoff_number(numbers[pick.id]), 'order_no': plan.order_no,
            'product': f"{labels[pick.route_warehouse_order_id]['factory_code']} · {labels[pick.route_warehouse_order_id]['product_name']}",
            'material': '成品' if refs[route_key(order)].department_code == 'finished' else f"{labels[pick.route_warehouse_order_id]['material_no']} · {labels[pick.route_warehouse_order_id]['material_name']}",
            'quantity': str(pick.handoff_quantity), 'department': names[refs[route_key(order)].department_code],
            'actor_username': users[pick.actor_user_id], 'created_at': business_iso(pick.created_at),
            'sources': '；'.join(sources.get(pick.id, [])), 'note': pick.note} for pick, order, plan in rows], total


def pick_sources(session, pick_ids):
    rows = session.execute(select_current(WarehouseAllocation.pick_id, ProductionPlan.order_no, WarehouseAllocation.quantity)
        .select_from(WarehouseAllocation).join(WarehouseLot, WarehouseLot.id == WarehouseAllocation.lot_id)
        .outerjoin(DepartmentWorkOrder, DepartmentWorkOrder.id == WarehouseLot.warehouse_order_id)
        .outerjoin(ProductionPlan, ProductionPlan.id == DepartmentWorkOrder.production_plan_id)
        .where(WarehouseAllocation.pick_id.in_(pick_ids)).order_by(WarehouseAllocation.lot_id))
    result = {}
    for pick_id, order_no, quantity in rows:
        result.setdefault(pick_id, []).append(f'{order_no or "无来源库存"} · {quantity}')
    return result
