from datetime import date

from database import SessionLocal
from domain.time import business_iso, utc_now
from query_filters import search_term, time_ordering
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from modules.customer_orders.persistence import CustomerOrder, CustomerOrderItem
from modules.errors import DomainError
from modules.sales.customer_api import customer_names_by_ids, resolve_customer


def serialize(session, orders):
    ids = {order.id for order in orders}
    items = session.scalars(select(CustomerOrderItem).where(CustomerOrderItem.order_id.in_(ids)).order_by(CustomerOrderItem.id))
    grouped = {}
    for item in items:
        grouped.setdefault(item.order_id, []).append({
            'id': item.id, 'order_quantity': item.order_quantity, 'product_name': item.product_name,
            'factory_code': item.factory_code, 'customer_code': item.customer_code, 'appearance': item.appearance,
        })
    names = customer_names_by_ids(session, {order.customer_id for order in orders})
    return [{'id': order.id, 'customer_id': order.customer_id, 'customer_name': names[order.customer_id],
        'is_closed': order.closed_at is not None, 'closed_at': business_iso(order.closed_at), 'revision': order.revision, 'order_no': order.order_no, 'order_date': order.order_date.isoformat(), 'delivery_date': order.delivery_date.isoformat(),
        'note': order.note, 'created_at': business_iso(order.created_at), 'items': grouped.get(order.id, [])} for order in orders]


def matching_order_products(term):
    item = CustomerOrderItem
    return select(item.order_id).where(or_(item.product_name.icontains(term, autoescape=True),
        item.factory_code.icontains(term, autoescape=True), item.customer_code.icontains(term, autoescape=True),
        item.appearance.icontains(term, autoescape=True)))


def list_orders(page, page_size, keyword='', *, product_keyword='', order_date_from: date | None = None,
                order_date_to: date | None = None, delivery_date_from: date | None = None, delivery_date_to: date | None = None,
                order_id: int | None = None, is_closed: bool | None = None, table_filters=None):
    date_ranges = ((CustomerOrder.order_date, order_date_from, order_date_to),
                   (CustomerOrder.delivery_date, delivery_date_from, delivery_date_to))
    for _, start, end in date_ranges:
        if start and end and start > end:
            raise DomainError('invalid_date_range', '开始日期不能晚于结束日期', status_code=422)
    with SessionLocal() as session:
        statement = select(CustomerOrder).where(CustomerOrder.order_no.icontains(keyword.strip(), autoescape=True))
        term = search_term(table_filters)
        if term:
            statement = statement.where(or_(CustomerOrder.order_no.icontains(term, autoescape=True),
                CustomerOrder.id.in_(matching_order_products(term))))
        if is_closed is not None:
            statement = statement.where(CustomerOrder.closed_at.is_not(None) if is_closed else CustomerOrder.closed_at.is_(None))
        if order_id is not None:
            statement = statement.where(CustomerOrder.id == order_id)
        if product_keyword.strip():
            statement = statement.where(CustomerOrder.id.in_(matching_order_products(product_keyword.strip())))
        for column, start, end in date_ranges:
            if start:
                statement = statement.where(column >= start)
            if end:
                statement = statement.where(column <= end)
        total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
        rows = session.scalars(statement.order_by(*time_ordering(table_filters, {'order_date': CustomerOrder.order_date, 'delivery_date': CustomerOrder.delivery_date}, (CustomerOrder.id.desc(),))).offset((page - 1) * page_size).limit(page_size)).all()
        return serialize(session, rows), total


def create_order(payload):
    try:
        with SessionLocal.begin() as session:
            resolve_customer(session, payload.customer_id, None, allow_create=False)
            order = CustomerOrder(**payload.model_dump(exclude={'items'}))
            session.add(order)
            session.flush()
            session.add_all(CustomerOrderItem(order_id=order.id, **item.model_dump()) for item in payload.items)
            session.flush()
            return serialize(session, [order])[0]
    except IntegrityError as exc:
        raise DomainError('customer_order_conflict', '订单号重复或产品归属冲突', status_code=409) from exc


def get_order(order_id):
    with SessionLocal() as session:
        order = session.get(CustomerOrder, order_id)
        if order is None:
            raise DomainError('customer_order_missing', '客户订单不存在', status_code=404)
        return serialize(session, [order])[0]


def close_order(order_id, payload, *, actor_user_id):
    with SessionLocal.begin() as session:
        order = session.scalar(select(CustomerOrder).where(CustomerOrder.id == order_id).with_for_update())
        if order is None:
            raise DomainError('customer_order_missing', '客户订单不存在', status_code=404)
        if order.closed_at is not None:
            return serialize(session, [order])[0]
        if order.revision != payload.expected_revision:
            raise DomainError('customer_order_changed', '订单已变化，请刷新后重试', status_code=409)
        order.closed_at, order.closed_by = utc_now(), actor_user_id
        order.revision += 1
        session.flush()
        return serialize(session, [order])[0]


__all__ = ['close_order', 'create_order', 'get_order', 'list_orders']
