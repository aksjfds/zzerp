"""Transaction-aware immutable customer-order references for planning."""
from sqlalchemy import or_, select

from modules.customer_orders.persistence import CustomerOrder, CustomerOrderItem
from modules.errors import DomainError


def require_plan_source(session, order_id, product_ids, *, allow_closed=False):
    order = session.scalar(select(CustomerOrder).where(CustomerOrder.id == order_id).with_for_update())
    if order is None:
        raise DomainError('customer_order_missing', '客户订单不存在', status_code=404)
    if order.closed_at is not None and not allow_closed:
        raise DomainError('customer_order_closed', '该客户订单已结单，不能创建生产计划', status_code=409)
    versions = dict(session.execute(select(CustomerOrderItem.product_id, CustomerOrderItem.version)
        .where(CustomerOrderItem.order_id == order_id)).all())
    if not set(product_ids) <= versions.keys():
        raise DomainError('plan_order_products', '生产计划产品必须来自所选客户订单')
    return order.customer_id, versions


def order_numbers(session, ids):
    return dict(session.execute(select(CustomerOrder.id, CustomerOrder.order_no).where(CustomerOrder.id.in_(ids))).all())


def shipment_source(session, order_id, *, lock=False):
    statement = select(CustomerOrder).where(CustomerOrder.id == order_id)
    if lock:
        statement = statement.with_for_update()
    order = session.scalar(statement)
    if order is None:
        raise DomainError('customer_order_missing', '客户订单不存在', status_code=404)
    items = session.scalars(select(CustomerOrderItem).where(CustomerOrderItem.order_id == order_id))
    return {'order_no': order.order_no, 'customer_id': order.customer_id, 'items': {item.product_id: shipment_item(item) for item in items}}


def shipment_item(item):
    return {
        'version': item.version, 'version_value': item.version_value, 'order_quantity': item.order_quantity,
        'factory_code': item.factory_code, 'product_name': item.product_name,
    }


def shipment_sources(session, order_ids):
    if not order_ids:
        return {}
    orders = session.scalars(select(CustomerOrder).where(CustomerOrder.id.in_(order_ids)))
    result = {order.id: {'order_no': order.order_no, 'customer_id': order.customer_id, 'items': {}} for order in orders}
    for item in session.scalars(select(CustomerOrderItem).where(CustomerOrderItem.order_id.in_(order_ids))):
        result[item.order_id]['items'][item.product_id] = shipment_item(item)
    if len(result) != len(order_ids):
        raise DomainError('customer_order_missing', '客户订单不存在', status_code=404)
    return result


def matching_shipment_items(order_no, product, *, search=""):
    statement = select(CustomerOrder.id, CustomerOrderItem.product_id).join(CustomerOrderItem, CustomerOrderItem.order_id == CustomerOrder.id)
    if order_no.strip():
        statement = statement.where(CustomerOrder.order_no.icontains(order_no.strip(), autoescape=True))
    if product.strip():
        statement = statement.where(or_(CustomerOrderItem.factory_code.icontains(product.strip(), autoescape=True),
            CustomerOrderItem.product_name.icontains(product.strip(), autoescape=True)))
    if search.strip():
        statement = statement.where(or_(*[field.icontains(search.strip(), autoescape=True) for field in (CustomerOrder.order_no, CustomerOrderItem.factory_code, CustomerOrderItem.product_name)]))
    return statement


__all__ = ['matching_shipment_items', 'order_dates_projection', 'order_numbers', 'order_source_records', 'require_plan_source', 'shipment_source', 'shipment_sources']


def order_source_records(session, order_ids):
    if not order_ids:
        return {}
    orders = session.scalars(select(CustomerOrder).where(CustomerOrder.id.in_(order_ids))).all()
    items = session.scalars(select(CustomerOrderItem).where(CustomerOrderItem.order_id.in_(order_ids)))
    result = {order.id: {'order_date': order.order_date, 'delivery_date': order.delivery_date, 'quantities': {}} for order in orders}
    for item in items:
        result[item.order_id]['quantities'][item.product_id] = item.order_quantity
    return result


def order_dates_projection():
    return select(CustomerOrder.id, CustomerOrder.order_date, CustomerOrder.delivery_date).subquery('source_order_dates')
