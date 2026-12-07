from domain.time import business_iso
from domain.warehouse import material_stock_key
from query_filters import search_term, time_ordering
from sqlalchemy import case, func, or_, select, tuple_

from database import SessionLocal
from domain.production_scope import execution_scope
from modules.engineering.model_api import Product
from modules.errors import DomainError
from modules.identity.read_api import usernames_by_ids
from modules.organization.read_api import (
    allows_pick_history,
    operation_names,
    is_warehouse,
)
from modules.planning.handoff_access import handoff_side_filter
from modules.planning.current_records import select_current
from modules.planning.handoff_lifecycle import handoff_number
from modules.planning.material_search import filter_dates
from modules.planning.persistence import (
    DepartmentHandoffTicket,
    DepartmentWorkOrder,
    PlanProductRoute,
    ProductionPlan,
    WarehouseAllocation,
    WarehouseLot,
    WarehousePick,
)
from modules.planning.plan_design import (
    handoff_contexts,
    item_key,
    material_labels,
    order_scope_filter,
    route_key,
    route_references,
)
from modules.planning.stock_metadata import stock_source_labels
from modules.planning.warehouse_stock import (
    lot_balances,
    warehouse_source_keys,
)


def department_warehouse_stocks(page, page_size, *, department_scope, department_code=None, table_filters=None):
    if department_scope is not None and department_code not in {None, department_scope}:
        raise DomainError('warehouse_stock_department_denied', '不能查看其他部门关联库存', status_code=403)
    scope = department_scope or department_code
    if not scope:
        raise DomainError('warehouse_stock_department_required', '请选择库存查看部门')
    if is_warehouse(scope):
        return warehouse_stocks(page, page_size, department_scope=department_scope, table_filters=table_filters)
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        orders = list(session.scalars(select_current(DepartmentWorkOrder).join(
            ProductionPlan, ProductionPlan.id == DepartmentWorkOrder.production_plan_id).where(
            ProductionPlan.status != 'draft', ProductionPlan.confirmed_at.is_not(None), order_scope_filter(scope))))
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
        return stock_page(session, statement, balances, page, page_size, table_filters=table_filters)


def warehouse_stocks(page, page_size, *, department_scope, keyword="", stock_location=None, date_from=None, date_to=None,
                     table_filters=None, grouped=False, lot_ids=None, finished_summary=False):
    if department_scope is not None and not is_warehouse(department_scope):
        raise DomainError('warehouse_stock_scope', '请从本人部门的仓库库存页签查看库存', status_code=403)
    targets = execution_scope(department_scope)
    if targets is not None and 'warehouse' not in targets:
        return [], 0
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        if stock_location is not None:
            if stock_location not in {'transit', 'finished', 'scrap'}:
                raise DomainError('warehouse_location_invalid', '请选择有效仓位')
            lot_ids = select_current(WarehouseLot.id).where(WarehouseLot.stock_location == stock_location,
                WarehouseLot.id.in_(lot_ids) if lot_ids is not None else True)
        balances = lot_balances(lot_ids=lot_ids)
        statement = select_current(balances).where(balances.c.available + balances.c.reserved_quantity > 0)
        statement = filter_dates(statement, balances.c.arrived_at, date_from, date_to, timestamp=True)
        statement = filter_stock_keyword(session, statement, balances, search_term(table_filters) or keyword, products_only=stock_location == 'finished')
        if finished_summary:
            return summarize_finished_stock(session, statement)
        if grouped:
            rows = session.execute(statement.order_by(balances.c.arrived_at.desc(), balances.c.lot_id.desc())).all()
            return group_stock_rows(session, rows)
        return stock_page(session, statement, balances, page, page_size, table_filters=table_filters)


def summarize_finished_stock(session, statement):
    rows = statement.subquery()
    lot = WarehouseLot
    product = case((rows.c.order_id.is_(None), lot.product_label),
                   else_=Product.factory_code + ' · ' + Product.product_name)
    result = [{'product': label, 'version_value': version, 'available_quantity': str(int(available)),
               'reserved_quantity': str(int(reserved))}
              for label, version, available, reserved in session.execute(
        select_current(product, rows.c.version_value, func.sum(rows.c.available), func.sum(rows.c.reserved_quantity))
        .select_from(rows).join(lot, lot.id == rows.c.lot_id).join(Product, Product.id == rows.c.product_id)
        .group_by(product, rows.c.version_value).order_by(func.max(rows.c.arrived_at).desc(), func.max(rows.c.lot_id).desc()))]
    return result, len(result)


def filter_stock_keyword(session, statement, balances, keyword, *, products_only=False):
    if keyword.strip():
        lot, order, route = WarehouseLot, DepartmentWorkOrder, PlanProductRoute
        statement = statement.join(lot, lot.id == balances.c.lot_id).outerjoin(
            order, order.id == balances.c.order_id).outerjoin(Product, Product.id == order.product_id
        ).outerjoin(route, (route.production_plan_id == order.production_plan_id)
            & (route.plan_item_id == order.plan_item_id) & (route.material_node_id == order.material_node_id)
            & (route.department_node_id == order.department_node_id))
        term = keyword.strip()
        fields = [lot.product_label, Product.factory_code, Product.product_name]
        if not products_only:
            fields.extend([lot.material_label, route.part_no, route.part_name])
        statement = statement.where(or_(*[field.icontains(term, autoescape=True) for field in fields]))
    return statement


def stock_page(session, statement, balances, page, page_size, table_filters=None):
    ordering = time_ordering(table_filters, {'arrival_date': balances.c.arrived_at},
                            (balances.c.arrived_at.desc(), balances.c.lot_id.desc()))
    if page_size is None:
        rows = session.execute(statement.order_by(*ordering)).all()
        return serialize_stock_rows(session, rows), len(rows)
    total = session.scalar(select_current(func.count()).select_from(statement.subquery())) or 0
    rows = session.execute(statement.order_by(*ordering).offset((page - 1) * page_size).limit(page_size)).all()
    return serialize_stock_rows(session, rows), total


def stock_display(row, lot, labels):
    label = labels[row.order_id] if row.order_id is not None else None
    product = f"{label['factory_code']} · {label['product_name']}" if label is not None else lot.product_label
    if row.stock_location == 'finished':
        return product, '成品'
    material = lot.material_label or f"{label['material_no']} · {label['material_name']}"
    return product, material


def load_stock_lots(session, rows):
    return {lot.id: lot for lot in session.scalars(select_current(WarehouseLot).where(
        WarehouseLot.id.in_({row.lot_id for row in rows})))}


def stock_display_labels(session, rows):
    order, route = DepartmentWorkOrder, PlanProductRoute
    order_ids = {row.order_id for row in rows if row.order_id is not None}
    if not order_ids:
        return {}
    labels = select_current(order.id, Product.factory_code, Product.product_name, route.part_no, route.part_name).select_from(order)
    labels = labels.join(Product, Product.id == order.product_id)
    labels = labels.join(route, (route.production_plan_id == order.production_plan_id) & (route.plan_item_id == order.plan_item_id)
        & (route.material_node_id == order.material_node_id) & (route.department_node_id == order.department_node_id))
    references = session.execute(labels.where(order.id.in_(order_ids))).all()
    combined = material_labels(session, {row.id for row in references if ' + ' in row.part_no})
    return {row.id: {'factory_code': row.factory_code, 'product_name': row.product_name,
        'material_no': combined[row.id]['material_no'] if row.id in combined else row.part_no,
        'material_name': row.part_name} for row in references}


def group_stock_rows(session, rows):
    if not rows:
        return [], 0
    lots = load_stock_lots(session, rows)
    labels = stock_display_labels(session, rows)
    groups, first_rows = {}, {}
    for rank, row in enumerate(rows):
        product, material = stock_display(row, lots[row.lot_id], labels)
        product_no, sep, product_name = product.partition(' · ')
        if not sep:
            product_no, product_name = '', product_no
        part_no, sep, part_name = material.partition(' · ')
        if not sep:
            part_no, part_name = '', part_no
        finished = not part_name or part_name == '成品'
        factory_code = (product_no if finished else part_no) or '—'
        name = (product_name if finished else '-'.join(filter(None, (product_name, part_name)))) or '—'
        key = (row.stock_location, factory_code, name)
        if key not in groups:
            groups[key] = {'stock_location': row.stock_location, 'factory_code': factory_code, 'name': name,
                'search_labels': {}, 'batch_ids': [], 'stock': None}
            first_rows[key] = row
        group = groups[key]
        group['batch_ids'].append(row.lot_id)
        group['search_labels'][(product, material)] = None
        group['oldest_rank'] = rank
    singletons = [first_rows[key] for key, group in groups.items() if len(group['batch_ids']) == 1]
    stocks = {row['id']: row for row in serialize_stock_rows(session, singletons, lots=lots, labels=labels)}
    for group in groups.values():
        group['stock'] = stocks.get(group['batch_ids'][0])
        group['search_labels'] = list(group['search_labels'])
    return list(groups.values()), len(groups)


def serialize_stock_rows(session, rows, *, lots=None, labels=None):
    if not rows:
        return []
    if labels is None:
        labels = stock_display_labels(session, rows)
    if lots is None:
        lots = load_stock_lots(session, rows)
    names = operation_names(session)
    sources = stock_source_labels(session, (lots[row.lot_id] for row in rows), names)
    result = []
    for row in rows:
        lot = lots[row.lot_id]
        product, material = stock_display(row, lot, labels)
        result.append({'stock_location': row.stock_location, 'id': row.lot_id, 'product_id': row.product_id, 'material_key': row.material_key,
        'frozen_transfer': row.frozen_issue_id is not None,
        'completed_department': names.get(lot.completed_department_code),
        'version_value': lot.version_value,
        'source_department': sources[row.lot_id],
        'processing_status': lot.processing_status,
        'product': product, 'material': material,
        'available_quantity': str(int(row.available)), 'reserved_quantity': str(int(row.reserved_quantity)),
        'arrival_date': business_iso(row.arrived_at, seconds=True)})
    return result




def warehouse_picks(page, page_size, *, department_scope, pick_id=None):
    if department_scope is not None and not allows_pick_history(department_scope):
        raise DomainError('warehouse_pick_history_scope', '当前账号不提供领料记录页面', status_code=403)
    with SessionLocal() as session:
        statement = select_current(WarehousePick, DepartmentWorkOrder, ProductionPlan).select_from(WarehousePick)\
            .join(DepartmentWorkOrder, DepartmentWorkOrder.id == WarehousePick.target_order_id)\
            .join(ProductionPlan, ProductionPlan.id == DepartmentWorkOrder.production_plan_id)
        if department_scope is not None and not is_warehouse(department_scope):
            statement = statement.where(order_scope_filter(department_scope))
        if is_warehouse(department_scope):
            statement = statement.where(WarehousePick.id.in_(select(DepartmentHandoffTicket.warehouse_pick_id).where(
                handoff_side_filter(department_scope, incoming=False))))
        if pick_id is not None:
            statement = statement.where(WarehousePick.id == pick_id)
        total = session.scalar(select_current(func.count()).select_from(statement.subquery())) or 0
        rows = session.execute(statement.order_by(WarehousePick.id.desc()).offset((page - 1) * page_size).limit(page_size)).all()
        labels = material_labels(session, {pick.route_warehouse_order_id for pick, order, plan in rows})
        refs = route_references(session, route_keys={route_key(order) for pick, order, plan in rows})
        names = operation_names(session)
        users = usernames_by_ids(session, {pick.actor_user_id for pick, order, plan in rows})
        sources = pick_sources(session, {pick.id for pick, order, plan in rows})
        numbers = dict(session.execute(select_current(DepartmentHandoffTicket.warehouse_pick_id, DepartmentHandoffTicket.id)
            .where(DepartmentHandoffTicket.warehouse_pick_id.in_({pick.id for pick, _, _ in rows}))).all())
        return [{'id': pick.id, 'ticket_no': handoff_number(numbers[pick.id]), 'plan_no': plan.plan_no,
            'product': f"{labels[pick.route_warehouse_order_id]['factory_code']} · {labels[pick.route_warehouse_order_id]['product_name']}",
            'material': '成品' if refs[route_key(order)].department_code == 'finished' else f"{labels[pick.route_warehouse_order_id]['material_no']} · {labels[pick.route_warehouse_order_id]['material_name']}",
            'quantity': str(pick.handoff_quantity), 'department': names[refs[route_key(order)].department_code],
            'actor_username': users[pick.actor_user_id], 'created_at': business_iso(pick.created_at),
            'sources': '；'.join(sources.get(pick.id, [])), 'note': pick.note} for pick, order, plan in rows], total


def pick_sources(session, pick_ids):
    rows = session.execute(select_current(WarehouseAllocation.pick_id, ProductionPlan.plan_no, WarehouseAllocation.quantity)
        .select_from(WarehouseAllocation).join(WarehouseLot, WarehouseLot.id == WarehouseAllocation.lot_id)
        .outerjoin(DepartmentWorkOrder, DepartmentWorkOrder.id == WarehouseLot.warehouse_order_id)
        .outerjoin(ProductionPlan, ProductionPlan.id == DepartmentWorkOrder.production_plan_id)
        .where(WarehouseAllocation.pick_id.in_(pick_ids)).order_by(WarehouseAllocation.lot_id))
    result = {}
    for pick_id, plan_no, quantity in rows:
        result.setdefault(pick_id, []).append(f'{plan_no or "无来源库存"} · {quantity}')
    return result
