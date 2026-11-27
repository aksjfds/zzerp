"""Customer-order shipments use shared handoffs and real finished-stock balances."""

from uuid import uuid5

from database import SessionLocal
from domain.time import business_iso, utc_now
from sqlalchemy import func, select

from modules.customer_orders.order_api import shipment_source
from modules.errors import DomainError
from modules.planning.current_records import select_current
from modules.planning.handoff_lifecycle import handoff_number
from modules.planning.persistence import DepartmentHandoffTicket, WarehouseLot
from modules.planning.warehouse_stock import lot_balances


def sales_stock_choices(order_id, product_ids):
    with SessionLocal() as session:
        source = shipment_source(session, order_id)
        if not set(product_ids) <= source['items'].keys():
            raise DomainError('sales_products_invalid', '请选择该订单的产品')
        balances = lot_balances()
        rows = session.execute(select_current(WarehouseLot, balances.c.available).join(
            balances, balances.c.lot_id == WarehouseLot.id).where(WarehouseLot.stock_location == 'finished',
            WarehouseLot.product_id.in_(product_ids), balances.c.available > 0).order_by(WarehouseLot.id)).all()
        usage = dict(session.execute(select(DepartmentHandoffTicket.sales_product_id, func.sum(DepartmentHandoffTicket.quantity))
            .where(DepartmentHandoffTicket.customer_order_id == order_id,
                DepartmentHandoffTicket.status.in_(('pending', 'received'))).group_by(DepartmentHandoffTicket.sales_product_id)).all())
        return {'data': [{'id': lot.id, 'product_id': lot.product_id, 'version_value': lot.version_value,
            'available_quantity': int(available), 'arrival_date': business_iso(lot.created_at)} for lot, available in rows
            if lot.finished_version == source['items'][lot.product_id]['version']],
            'remaining': {product_id: max(source['items'][product_id]['order_quantity'] - int(usage.get(product_id, 0)), 0)
                for product_id in product_ids}}


def create_sales_dispatch(order_id, payload, *, actor_user_id):
    with SessionLocal.begin() as session:
        source = shipment_source(session, order_id, lock=True)
        data = payload.model_dump(mode='json')
        ids = {line.lot_id: uuid5(payload.request_id, str(line.lot_id)) for line in payload.lines}
        previous = list(session.scalars(select(DepartmentHandoffTicket).where(DepartmentHandoffTicket.kind == 'sales',
            DepartmentHandoffTicket.payload['request_id'].as_string() == str(payload.request_id))))
        if previous:
            if len(previous) != len(ids) or any(row.customer_order_id != order_id or row.payload != data or row.actor_user_id != actor_user_id for row in previous):
                raise DomainError('sales_request_conflict', '此提交标识已用于其他销售出库', status_code=409)
            if any(row.status == 'cancelled' for row in previous):
                raise DomainError('sales_request_cancelled', '此申请已取消，请重新选择库存', status_code=409)
            return {'ids': [row.id for row in previous]}
        lots = {lot.id: lot for lot in session.scalars(select_current(WarehouseLot).where(
            WarehouseLot.id.in_(ids)).order_by(WarehouseLot.id).with_for_update())}
        balances = lot_balances()
        available = dict(session.execute(select_current(balances.c.lot_id, balances.c.available).where(balances.c.lot_id.in_(ids))).all())
        quantities = {}
        for line in payload.lines:
            item, lot = source['items'].get(line.product_id), lots.get(line.lot_id)
            if item is None or lot is None or lot.stock_location != 'finished' or (lot.product_id, lot.finished_version) != (line.product_id, item['version']):
                raise DomainError('sales_stock_mismatch', '请选择订单产品相同版本的有效成品库存', status_code=409)
            if line.quantity > available.get(lot.id, 0):
                raise DomainError('sales_stock_insufficient', '所选成品可用库存不足，请刷新后重试', status_code=409)
            quantities[line.product_id] = quantities.get(line.product_id, 0) + line.quantity
        used = dict(session.execute(select(DepartmentHandoffTicket.sales_product_id, func.sum(DepartmentHandoffTicket.quantity))
            .where(DepartmentHandoffTicket.customer_order_id == order_id, DepartmentHandoffTicket.status.in_(('pending', 'received')))
            .group_by(DepartmentHandoffTicket.sales_product_id)).all())
        if any(quantity + used.get(product_id, 0) > source['items'][product_id]['order_quantity'] for product_id, quantity in quantities.items()):
            raise DomainError('sales_order_exceeded', '出库数量超过订单剩余未出数量（含待出库票）', status_code=409)
        documents = []
        for line in payload.lines:
            row = DepartmentHandoffTicket(kind='sales', department_code='warehouse', customer_order_id=order_id,
                sales_product_id=line.product_id, sales_lot_id=line.lot_id, quantity=line.quantity,
                payload=data, request_id=ids[line.lot_id], actor_user_id=actor_user_id)
            session.add(row)
            documents.append(row)
        session.flush()
        return {'ids': [row.id for row in documents]}


def act_on_sales_dispatch(document_id, payload, *, confirm, department_scope, actor_user_id):
    if department_scope != 'warehouse':
        raise DomainError('sales_dispatch_scope', '仅仓库可以确认或取消销售出库票', status_code=403)
    with SessionLocal.begin() as session:
        seed = session.get(DepartmentHandoffTicket, document_id)
        if seed is None or seed.kind != 'sales':
            raise DomainError('sales_dispatch_missing', '销售出库票不存在', status_code=404)
        shipment_source(session, seed.customer_order_id, lock=True)
        session.scalar(select(WarehouseLot).where(WarehouseLot.id == seed.sales_lot_id).with_for_update())
        row = session.scalar(select(DepartmentHandoffTicket).where(DepartmentHandoffTicket.id == document_id)
            .with_for_update().execution_options(populate_existing=True))
        if (confirm and row.status == 'received') or (not confirm and row.status == 'cancelled'):
            return {'id': row.id, 'ticket_no': handoff_number(row.id), 'status': row.status, 'revision': row.revision}
        if row.status != 'pending' or row.revision != payload.expected_revision:
            raise DomainError('sales_dispatch_changed', '销售出库票已变化，请刷新后重试', status_code=409)
        if confirm:
            balances = lot_balances()
            available = session.scalar(select_current(balances.c.available).where(balances.c.lot_id == row.sales_lot_id))
            if available is None or available < 0:
                raise DomainError('sales_stock_changed', '成品库存已变化，请刷新后核对', status_code=409)
            row.status = 'received'
            row.confirmed_at = row.received_at = utc_now()
            row.confirmed_by = row.received_by = actor_user_id
        else:
            row.status = 'cancelled'
        row.revision += 1
        session.flush()
        return {'id': row.id, 'ticket_no': handoff_number(row.id), 'status': row.status, 'revision': row.revision}


def serialize_sales_tickets(session, ids):
    if not ids:
        return []
    rows = list(session.scalars(select(DepartmentHandoffTicket).where(DepartmentHandoffTicket.id.in_(ids), DepartmentHandoffTicket.kind == 'sales')))
    sources = {order_id: shipment_source(session, order_id) for order_id in {row.customer_order_id for row in rows}}
    result = []
    for row in rows:
        source = sources[row.customer_order_id]
        item = source['items'][row.sales_product_id]
        result.append({'id': row.id, 'ticket_no': handoff_number(row.id), 'revision': row.revision, 'status': row.status,
            'department_code': 'warehouse', 'kind': 'sales', 'action': 'confirm' if row.status == 'pending' else 'none',
            'source_record_id': None, 'receipt_id': None, 'target_work_order_id': None, 'can_receive': False,
            'is_finished': True, 'document_type': 'normal', 'worker_name': '', 'piecework_process': '',
            'outsource_available_quantity': None, 'outsource_pending_return': False,
            'plan_no': '', 'order_no': source['order_no'], 'plan_status': 'confirmed',
            'version_value': item['version_value'], 'factory_code': item['factory_code'], 'product_name': item['product_name'], 'material_no': item['factory_code'],
            'material_name': '成品', 'source_department': '仓库部', 'target_department': '客户',
            'quantity': row.quantity, 'received_quantity': '0', 'created_at': business_iso(row.created_at), 'note': row.payload['note']})
    return result
