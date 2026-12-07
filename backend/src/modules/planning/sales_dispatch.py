"""One sales handoff per submission, with physical-stock allocations."""

from collections import defaultdict

from domain.time import business_iso, utc_now
from sqlalchemy import func, or_, select
from sqlalchemy.orm import aliased

from database import SessionLocal
from modules.customer_orders.order_api import order_dates_projection, shipment_source, shipment_sources
from modules.engineering.model_api import Product
from modules.errors import DomainError
from modules.identity.read_api import usernames_by_ids
from modules.planning.handoff_lifecycle import handoff_number
from modules.planning.persistence import (
    DepartmentHandoffTicket,
    HandoffStockAllocation,
    WarehouseLot,
)
from modules.planning.warehouse_stock import lock_handoff_stock
from modules.planning.work_order_access import require_execution_target
from modules.sales.customer_api import customer_names_by_ids


def sales_quantities(order_ids, statuses):
    document, allocation = DepartmentHandoffTicket, HandoffStockAllocation
    return select(document.customer_order_id, allocation.product_id, func.sum(allocation.quantity)).join(
        allocation, allocation.handoff_id == document.id).where(document.kind == 'sales',
        document.customer_order_id.in_(order_ids), document.status.in_(statuses)
    ).group_by(document.customer_order_id, allocation.product_id)


def sales_stock_choices(order_id, product_ids):
    raise DomainError('sales_order_mapping_pending', '销售出库暂未接入新版订单明细', status_code=409)


def create_sales_dispatch(order_id, payload, *, actor_user_id):
    raise DomainError('sales_order_mapping_pending', '销售出库暂未接入新版订单明细', status_code=409)


def matching_shipment_items(order_no, product, *, search=''):
    source = order_dates_projection()
    allocation = aliased(HandoffStockAllocation)
    statement = select(source.c.id, allocation.product_id).select_from(source).join(
        allocation, allocation.customer_order_id == source.c.id).join(Product, Product.id == allocation.product_id)
    if order_no.strip():
        statement = statement.where(source.c.order_no.icontains(order_no.strip(), autoescape=True))
    for term, fields in ((product.strip(), (Product.factory_code, Product.product_name)),
                         (search.strip(), (source.c.order_no, Product.factory_code, Product.product_name))):
        if term:
            statement = statement.where(or_(*(field.icontains(term, autoescape=True) for field in fields)))
    return statement


def act_on_sales_dispatch(document_id, payload, *, confirm, department_scope, actor_user_id):
    if department_scope != 'warehouse':
        raise DomainError('sales_dispatch_scope', '仅仓库可以确认或取消销售出库票', status_code=403)
    require_execution_target(department_scope, 'warehouse')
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
    sources = shipment_sources(session, {row.customer_order_id for row in rows})
    customers = customer_names_by_ids(session, {source['customer_id'] for source in sources.values()})
    names = usernames_by_ids(session, {row.confirmed_by or row.actor_user_id for row in rows}) if details else {}
    lines = defaultdict(list)
    facts = select(allocation.handoff_id, allocation.product_id, Product.factory_code, Product.product_name,
        WarehouseLot.version_value, func.sum(allocation.quantity)).select_from(allocation).join(
        WarehouseLot, WarehouseLot.id == allocation.lot_id).join(Product, Product.id == allocation.product_id
        ).where(allocation.handoff_id.in_(ids)).group_by(allocation.handoff_id, allocation.product_id,
            Product.factory_code, Product.product_name, WarehouseLot.version_value).order_by(allocation.product_id, WarehouseLot.version_value)
    for document_id, product_id, factory_code, product_name, version, quantity in session.execute(facts):
        lines[document_id].append({'product_id': product_id, 'factory_code': factory_code,
            'product_name': product_name, 'version_value': version, 'quantity': int(quantity)})
    result = {}
    for row in rows:
        source = sources[row.customer_order_id]
        items = [line | {'status': row.status} for line in lines[row.id]]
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
