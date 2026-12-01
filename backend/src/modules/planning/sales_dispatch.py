"""One sales handoff per submission, with physical-stock allocations."""

from collections import defaultdict

from database import SessionLocal
from domain.time import business_iso, utc_now
from sqlalchemy import func, select, tuple_
from sqlalchemy.exc import IntegrityError

from modules.customer_orders.order_api import shipment_source
from modules.errors import DomainError
from modules.identity.read_api import usernames_by_ids
from modules.planning.current_records import select_current
from modules.planning.handoff_lifecycle import handoff_number
from modules.planning.persistence import (
    DepartmentHandoffTicket,
    HandoffStockAllocation,
    WarehouseLot,
)
from modules.planning.warehouse_stock import (
    lock_handoff_stock,
    lot_balances,
    save_handoff_stock,
    stock_distribution,
)
from modules.sales.customer_api import customer_names_by_ids


def sales_quantities(order_ids, statuses):
    document, allocation = DepartmentHandoffTicket, HandoffStockAllocation
    return select(document.customer_order_id, allocation.product_id, func.sum(allocation.quantity)).join(
        allocation, allocation.handoff_id == document.id).where(document.kind == 'sales',
        document.customer_order_id.in_(order_ids), document.status.in_(statuses)
    ).group_by(document.customer_order_id, allocation.product_id)


def order_usage(session, order_id):
    return {product: int(quantity) for _, product, quantity in session.execute(
        sales_quantities([order_id], ('pending', 'received')))}


def sale_stock_condition(items, product_ids):
    return (WarehouseLot.stock_location == 'finished') & tuple_(WarehouseLot.product_id, WarehouseLot.version).in_(
        [(product_id, items[product_id]['version']) for product_id in product_ids])


def sales_stock_choices(order_id, product_ids):
    with SessionLocal() as session:
        source = shipment_source(session, order_id)
        if not set(product_ids) <= source['items'].keys():
            raise DomainError('sales_products_invalid', '请选择该订单的产品')
        balances = lot_balances()
        quantities = dict(session.execute(select_current(WarehouseLot.product_id, func.sum(balances.c.available)).join(
            balances, balances.c.lot_id == WarehouseLot.id).where(
            sale_stock_condition(source['items'], product_ids), balances.c.available > 0
        ).group_by(WarehouseLot.product_id)).all())
        used = order_usage(session, order_id)
        return {'data': [{'product_id': product_id, 'stock_location': 'finished',
            'factory_code': source['items'][product_id]['factory_code'], 'product_name': source['items'][product_id]['product_name'],
            'version_value': source['items'][product_id]['version_value'], 'available_quantity': str(int(available))}
            for product_id, available in quantities.items()],
            'remaining': {product_id: max(source['items'][product_id]['order_quantity'] - used.get(product_id, 0), 0)
                for product_id in product_ids}}


def create_sales_dispatch(order_id, payload, *, actor_user_id):
    try:
        with SessionLocal.begin() as session:
            source = shipment_source(session, order_id, lock=True)
            data = payload.model_dump(mode='json')
            document = DepartmentHandoffTicket
            previous = session.scalar(select(document).where(document.request_id == payload.request_id))
            if previous is not None:
                if (previous.kind, previous.customer_order_id, previous.payload, previous.actor_user_id) != (
                    'sales', order_id, data, actor_user_id):
                    raise DomainError('sales_request_conflict', '此提交标识已用于其他销售出库', status_code=409)
                if previous.status == 'cancelled':
                    raise DomainError('sales_request_cancelled', '此申请已取消，请重新选择库存', status_code=409)
                return {'id': previous.id}
            quantities = {line.product_id: line.quantity for line in payload.lines}
            items = source['items']
            if not quantities.keys() <= items.keys():
                raise DomainError('sales_products_invalid', '请选择该订单的产品')
            used = order_usage(session, order_id)
            if any(quantity + used.get(product_id, 0) > items[product_id]['order_quantity'] for product_id, quantity in quantities.items()):
                raise DomainError('sales_order_exceeded', '出库数量超过订单剩余未出数量（含待出库票）', status_code=409)
            lots = {lot.id: lot for lot in session.scalars(select_current(WarehouseLot).where(
                sale_stock_condition(items, quantities)).order_by(WarehouseLot.id).with_for_update())}
            balances = lot_balances()
            pools = defaultdict(list)
            for lot_id, available in session.execute(select_current(balances.c.lot_id, balances.c.available)
                .where(balances.c.lot_id.in_(lots), balances.c.available > 0).order_by(balances.c.lot_id)):
                lot = lots[lot_id]
                pools[lot.product_id].append((lot, int(available)))
            allocations = [allocation for product_id, quantity in quantities.items()
                for allocation in stock_distribution(pools[product_id], quantity)]
            row = document(kind='sales', department_code='warehouse', customer_order_id=order_id,
                quantity=sum(quantities.values()), payload=data, request_id=payload.request_id, actor_user_id=actor_user_id)
            session.add(row)
            session.flush()
            save_handoff_stock(session, row, allocations)
            return {'id': row.id}
    except IntegrityError as exc:
        raise DomainError('sales_dispatch_conflict', '出库库存或申请状态已变化，请刷新后重试', status_code=409) from exc


def act_on_sales_dispatch(document_id, payload, *, confirm, department_scope, actor_user_id):
    if department_scope != 'warehouse':
        raise DomainError('sales_dispatch_scope', '仅仓库可以确认或取消销售出库票', status_code=403)
    with SessionLocal.begin() as session:
        seed = session.get(DepartmentHandoffTicket, document_id)
        if seed is None or seed.kind != 'sales':
            raise DomainError('sales_dispatch_missing', '销售出库票不存在', status_code=404)
        shipment_source(session, seed.customer_order_id, lock=True)
        row = session.scalar(select(DepartmentHandoffTicket).where(DepartmentHandoffTicket.id == document_id)
            .with_for_update().execution_options(populate_existing=True))
        if row is None:
            raise DomainError('sales_dispatch_missing', '销售出库票不存在', status_code=404)
        if (confirm and row.status == 'received') or (not confirm and row.status == 'cancelled'):
            return {'id': row.id, 'ticket_no': handoff_number(row.id), 'status': row.status, 'revision': row.revision}
        if row.status != 'pending' or row.revision != payload.expected_revision:
            raise DomainError('sales_dispatch_changed', '销售出库票已变化，请刷新后重试', status_code=409)
        if confirm:
            lock_handoff_stock(session, row)
            row.status = 'received'
            row.confirmed_at = row.received_at = utc_now()
            row.confirmed_by = row.received_by = actor_user_id
        else:
            row.status = 'cancelled'
        row.revision += 1
        session.flush()
        return {'id': row.id, 'ticket_no': handoff_number(row.id), 'status': row.status, 'revision': row.revision}


def sales_shipment_index(*, received_only=False, matching=None):
    document = DepartmentHandoffTicket
    timestamp = document.confirmed_at if received_only else document.created_at
    query = select(document.id, document.quantity, timestamp.label('created_at'),
        document.payload['note'].as_string().label('note')).where(document.kind == 'sales')
    if received_only:
        query = query.where(document.status == 'received')
    if matching is not None:
        allocation = HandoffStockAllocation
        query = query.where(select(allocation.handoff_id).where(
            allocation.handoff_id == document.id, matching).exists())
    return query


def serialize_sales_tickets(session, ids):
    return list(serialize_sales_shipments(session, ids, details=False).values())


def serialize_sales_shipments(session, ids, *, details=True):
    if not ids:
        return {}
    document, allocation = DepartmentHandoffTicket, HandoffStockAllocation
    rows = list(session.scalars(select(document).where(document.id.in_(ids), document.kind == 'sales')))
    sources = {order_id: shipment_source(session, order_id) for order_id in {row.customer_order_id for row in rows}}
    customers = customer_names_by_ids(session, {source['customer_id'] for source in sources.values()})
    names = usernames_by_ids(session, {row.confirmed_by or row.actor_user_id for row in rows}) if details else {}
    lines = defaultdict(list)
    for document_id, product_id, quantity in session.execute(select(
        allocation.handoff_id, allocation.product_id, func.sum(allocation.quantity)
    ).where(allocation.handoff_id.in_(ids)).group_by(allocation.handoff_id, allocation.product_id).order_by(allocation.product_id)):
        lines[document_id].append((product_id, int(quantity)))
    result = {}
    for row in rows:
        source = sources[row.customer_order_id]
        items = [source['items'][product_id] | {'product_id': product_id, 'quantity': quantity, 'status': row.status}
            for product_id, quantity in lines[row.id]]
        labels = {key: '、'.join(dict.fromkeys(item[key] for item in items))
            for key in ('factory_code', 'product_name', 'version_value')}
        record = {'id': row.id, 'ticket_no': handoff_number(row.id), 'revision': row.revision, 'status': row.status,
            'department_code': 'warehouse', 'kind': 'sales', 'action': 'confirm' if row.status == 'pending' else 'none',
            'source_record_id': None, 'receipt_id': None, 'target_work_order_id': None, 'can_receive': False,
            'is_finished': True, 'document_type': 'normal', 'worker_name': '', 'piecework_process': '',
            'outsource_available_quantity': None, 'outsource_pending_return': False,
            'plan_no': '', 'order_no': source['order_no'], 'plan_status': 'confirmed',
            'material_no': labels['factory_code'], 'material_name': '成品', 'source_department': 'ZZ',
            'target_department': customers[source['customer_id']], 'quantity': row.quantity, 'received_quantity': '0',
            'created_at': business_iso(row.created_at), 'issued_at': business_iso(row.confirmed_at), 'note': row.payload['note']} | labels
        if details:
            record |= {'sales_lines': [{key: item[key] for key in ('product_id', 'factory_code', 'product_name', 'version_value', 'quantity', 'status')}
                    for item in items], 'shipped_quantity': row.quantity if row.status == 'received' else 0,
                'issued_actor': names[row.confirmed_by or row.actor_user_id], 'receipt_applicable': False,
                'receipt_quantity': None, 'difference_quantity': None, 'issue_note': row.payload['note'],
                'receipt_at': None, 'receipt_actor': None, 'receipt_note': None}
        result[row.id] = record
    return {key: result[key] for key in ids if key in result}
