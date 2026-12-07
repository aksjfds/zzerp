"""Transaction-aware immutable customer-order references for planning."""
from sqlalchemy import select

from modules.customer_orders.persistence import CustomerOrder, CustomerOrderItem
from modules.errors import DomainError


def require_plan_source(session, order_id, item_ids, *, allow_closed=False):
    order = session.scalar(select(CustomerOrder).where(CustomerOrder.id == order_id).with_for_update())
    if order is None:
        raise DomainError('customer_order_missing', '客户订单不存在', status_code=404)
    if order.closed_at is not None and not allow_closed:
        raise DomainError('customer_order_closed', '该客户订单已结单，不能创建生产计划', status_code=409)
    ids = set(session.scalars(select(CustomerOrderItem.id).where(CustomerOrderItem.order_id == order_id,
        CustomerOrderItem.id.in_(item_ids))))
    if ids != set(item_ids):
        raise DomainError('plan_order_items', '生产计划明细必须关联所选客户订单的产品行')
    return order.customer_id


def order_numbers(session, ids):
    return dict(session.execute(select(CustomerOrder.id, CustomerOrder.order_no).where(CustomerOrder.id.in_(ids))).all())


def shipment_source(session, order_id, *, lock=False):
    statement = select(CustomerOrder).where(CustomerOrder.id == order_id)
    order = session.scalar(statement.with_for_update() if lock else statement)
    if order is None:
        raise DomainError('customer_order_missing', '客户订单不存在', status_code=404)
    return {'order_no': order.order_no, 'customer_id': order.customer_id}


def shipment_sources(session, order_ids):
    orders = session.scalars(select(CustomerOrder).where(CustomerOrder.id.in_(order_ids)))
    return {order.id: {'order_no': order.order_no, 'customer_id': order.customer_id} for order in orders}


def order_source_records(session, order_ids):
    if not order_ids:
        return {}
    orders = session.scalars(select(CustomerOrder).where(CustomerOrder.id.in_(order_ids))).all()
    items = session.scalars(select(CustomerOrderItem).where(CustomerOrderItem.order_id.in_(order_ids)))
    result = {order.id: {'order_date': order.order_date, 'delivery_date': order.delivery_date, 'quantities': {}, 'appearances': {}, 'product_names': {}} for order in orders}
    for item in items:
        result[item.order_id]['quantities'][item.id] = item.order_quantity
        result[item.order_id]['appearances'][item.id] = item.appearance
        result[item.order_id]['product_names'][item.id] = item.product_name
    return result


def order_dates_projection():
    return select(CustomerOrder.id, CustomerOrder.order_no, CustomerOrder.order_date, CustomerOrder.delivery_date).subquery('source_order_dates')
