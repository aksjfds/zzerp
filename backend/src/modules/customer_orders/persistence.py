from datetime import date, datetime

from database import Base
from sqlalchemy import (
    TIMESTAMP,
    BigInteger,
    CheckConstraint,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column


class CustomerOrder(Base):
    __tablename__ = 'customer_order'
    __table_args__ = (UniqueConstraint('order_no'), UniqueConstraint('id', 'customer_id'),
        CheckConstraint('delivery_date >= order_date'), CheckConstraint('revision > 0'),
        CheckConstraint('(closed_at IS NULL) = (closed_by IS NULL)'), Index('idx_customer_order_closed', 'closed_at', 'id'))
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    customer_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('customer.id'), nullable=False)
    order_no: Mapped[str] = mapped_column(Text, nullable=False)
    order_date: Mapped[date] = mapped_column(Date, nullable=False)
    delivery_date: Mapped[date] = mapped_column(Date, nullable=False)
    closed_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    closed_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('users.id'), nullable=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('1'))
    note: Mapped[str] = mapped_column(Text, nullable=False, default='')
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), server_default=text('CURRENT_TIMESTAMP'))


class CustomerOrderItem(Base):
    __tablename__ = 'customer_order_item'
    __table_args__ = (ForeignKeyConstraint(['order_id', 'customer_id'], ['customer_order.id', 'customer_order.customer_id']),
        UniqueConstraint('order_id', 'product_id', 'version', name='uq_customer_order_item_product_version'),
        ForeignKeyConstraint(['product_id', 'customer_id'], ['product.id', 'product.customer_id']),
        ForeignKeyConstraint(['product_id', 'version'], ['product_version.product_id', 'product_version.version']),
        Index('idx_customer_order_item_version', 'product_id', 'version'), CheckConstraint('order_quantity > 0'),)
    order_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    product_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    customer_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    order_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    version_value: Mapped[str] = mapped_column(Text, nullable=False)
    product_name: Mapped[str] = mapped_column(Text, nullable=False)
    factory_code: Mapped[str] = mapped_column(Text, nullable=False)
