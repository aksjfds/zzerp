"""Production plans, execution routes and production history."""

from datetime import date, datetime
from uuid import UUID

from domain.outsourcing import OUTSOURCE_PROCESS_NAMES
from sqlalchemy import (
    JSON,
    TIMESTAMP,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Sequence,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base
from modules.engineering.model_api import Product, ProductVersion

JSON_TYPE = JSON(none_as_null=True).with_variant(JSONB(none_as_null=True), "postgresql")


class DepartmentHandoffTicket(Base):
    __tablename__ = 'department_handoff_ticket'
    __table_args__ = (
        CheckConstraint("kind IN ('movement', 'warehouse', 'rework', 'repair', 'sales')", name='ck_handoff_kind'),
        CheckConstraint("(kind = 'sales' AND work_order_id IS NULL AND customer_order_id IS NOT NULL AND department_code = 'warehouse' AND target_work_order_id IS NULL AND target_department_code IS NULL AND source_units_per_item = 1 AND status IN ('pending', 'cancelled', 'received')) OR (kind <> 'sales' AND work_order_id IS NOT NULL AND customer_order_id IS NULL)", name='ck_handoff_sales'),
        CheckConstraint("status IN ('pending', 'confirmed', 'received', 'cancelled', 'revoked')", name='ck_handoff_status'),
        CheckConstraint('revision > 0', name='ck_handoff_revision'),
        CheckConstraint('quantity > 0 AND quantity <= 9007199254740991 AND source_units_per_item > 0', name='ck_handoff_quantity'),
        CheckConstraint("(issue_movement_id IS NULL OR kind = 'movement') AND (warehouse_pick_id IS NULL OR kind = 'warehouse') AND (rework_event_id IS NULL OR kind = 'rework') AND (repair_case_id IS NULL OR kind = 'repair')", name='ck_handoff_result_kind'),
        CheckConstraint("(status IN ('confirmed', 'received', 'revoked') AND confirmed_at IS NOT NULL AND confirmed_by IS NOT NULL AND num_nonnulls(issue_movement_id, warehouse_pick_id, rework_event_id, repair_case_id) = CASE WHEN kind = 'sales' THEN 0 ELSE 1 END) OR (status IN ('pending', 'cancelled') AND confirmed_at IS NULL AND confirmed_by IS NULL AND num_nonnulls(issue_movement_id, warehouse_pick_id, rework_event_id, repair_case_id) = 0)", name='ck_handoff_result'),
        CheckConstraint("(status = 'received' AND received_at IS NOT NULL AND received_by IS NOT NULL) OR (status <> 'received' AND received_at IS NULL AND received_by IS NULL)", name='ck_handoff_received'),
        UniqueConstraint('issue_movement_id', name='uq_handoff_issue'),
        UniqueConstraint('warehouse_pick_id', name='uq_handoff_warehouse'),
        UniqueConstraint('rework_event_id', name='uq_handoff_rework'),
        UniqueConstraint('repair_case_id', name='uq_handoff_repair'),
        Index('idx_handoff_pending_source', 'work_order_id', postgresql_where=text("status = 'pending'")),
        Index('idx_handoff_target', 'target_work_order_id', 'id'),
        Index('idx_handoff_department', 'department_code', 'status', 'id'),
        Index('idx_handoff_recipient', 'target_department_code', 'status', 'id'),
        Index('idx_handoff_sales_order', 'customer_order_id', 'status'),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    work_order_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('department_work_order.id', ondelete='CASCADE'), nullable=True)
    customer_order_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('customer_order.id'), nullable=True)
    department_code: Mapped[str] = mapped_column(Text, ForeignKey('production_operation.code'), nullable=False)
    target_department_code: Mapped[str | None] = mapped_column(Text, ForeignKey('production_operation.code'), nullable=True)
    target_work_order_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('department_work_order.id'), nullable=True)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'pending'"))
    revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('1'))
    quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    source_units_per_item: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('1'))
    request_id: Mapped[UUID] = mapped_column(Uuid, nullable=False, unique=True)
    payload: Mapped[dict] = mapped_column(JSON_TYPE, nullable=False)
    actor_user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('users.id'), nullable=False)
    issue_movement_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('department_work_order_movement.id', use_alter=True, name='fk_handoff_issue'), nullable=True)
    warehouse_pick_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('warehouse_pick.id', use_alter=True, name='fk_handoff_warehouse'), nullable=True)
    rework_event_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('qc_rework_event.id', use_alter=True, name='fk_handoff_rework'), nullable=True)
    repair_case_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('qc_repair_case.id', use_alter=True, name='fk_handoff_repair'), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=text('CURRENT_TIMESTAMP'))
    confirmed_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    confirmed_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('users.id'), nullable=True)
    received_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    received_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('users.id'), nullable=True)


class PurchaseOrder(Base):
    __tablename__ = 'purchase_order'
    __table_args__ = (
        CheckConstraint('quantity > 0 AND quantity <= 9007199254740991', name='ck_purchase_order_quantity'),
        CheckConstraint("length(vendor) BETWEEN 1 AND 100 AND vendor ~ '[^[:space:]]'", name='ck_purchase_order_vendor'),
        CheckConstraint("length(purchase_no) BETWEEN 1 AND 100 AND purchase_no ~ '[^[:space:]]'", name='ck_purchase_order_number'),
        UniqueConstraint('request_id', name='uq_purchase_order_request'),
        Index('idx_purchase_order_work_order', 'work_order_id', 'id'),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    work_order_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('department_work_order.id'), nullable=False)
    vendor: Mapped[str] = mapped_column(Text, nullable=False)
    purchase_no: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False, default='')
    request_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    actor_user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('users.id'), nullable=False)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=text('CURRENT_TIMESTAMP'))
    revoked_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    revoked_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('users.id'), nullable=True)
    revoke_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class PurchaseReceipt(Base):
    __tablename__ = 'purchase_receipt'
    __table_args__ = (
        CheckConstraint('quantity > 0 AND quantity <= 9007199254740991', name='ck_purchase_receipt_quantity'),
        UniqueConstraint('request_id', name='uq_purchase_receipt_request'),
        Index('idx_purchase_receipt_active_order', 'purchase_order_id', postgresql_where=text('revoked_at IS NULL')),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    purchase_order_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('purchase_order.id'), nullable=False)
    quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False, default='')
    request_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    actor_user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('users.id'), nullable=False)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=text('CURRENT_TIMESTAMP'))
    revoked_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    revoked_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('users.id'), nullable=True)
    revoke_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class OutsourceDispatch(Base):
    __tablename__ = 'outsource_dispatch'
    __table_args__ = (
        CheckConstraint('(receipt_id IS NULL) <> (rework_receipt_id IS NULL)', name='ck_outsource_dispatch_source'),
        Index('idx_outsource_dispatch_rework', 'rework_receipt_id', 'id'),
        CheckConstraint('process IN (' + ', '.join(f"'{process}'" for process in OUTSOURCE_PROCESS_NAMES) + ')',
                        name='ck_outsource_process'),
        CheckConstraint("length(btrim(vendor)) BETWEEN 1 AND 100 AND vendor ~ '[^[:space:]]'", name='ck_outsource_vendor'),
        CheckConstraint('quantity > 0 AND quantity <= 9007199254740991', name='ck_outsource_dispatch_quantity'),
        UniqueConstraint('request_id', name='uq_outsource_dispatch_request'),
        Index('idx_outsource_dispatch_receipt', 'receipt_id', 'id'),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    revoked_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    revoked_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('users.id'), nullable=True)
    revoke_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    receipt_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('department_work_order_movement.id'), nullable=True)
    rework_receipt_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('qc_rework_event.id', name='fk_outsource_dispatch_rework', use_alter=True), nullable=True)
    process: Mapped[str] = mapped_column(Text, nullable=False)
    vendor: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False, default='')
    request_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    actor_user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('users.id'), nullable=False)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=text('CURRENT_TIMESTAMP'))


class OutsourceReturn(Base):
    __tablename__ = 'outsource_return'
    __table_args__ = (
        CheckConstraint('quantity > 0 AND quantity <= 9007199254740991', name='ck_outsource_return_quantity'),
        UniqueConstraint('request_id', name='uq_outsource_return_request'),
        Index('idx_outsource_return_dispatch', 'dispatch_id', 'id'),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    revoked_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    revoked_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('users.id'), nullable=True)
    revoke_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    dispatch_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('outsource_dispatch.id'), nullable=False)
    quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False, default='')
    request_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    actor_user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('users.id'), nullable=False)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=text('CURRENT_TIMESTAMP'))


class ProductionPlan(Base):
    __tablename__ = "production_plan"
    __table_args__ = (
        UniqueConstraint('id', 'customer_order_id', name='uq_plan_order_source'),
        ForeignKeyConstraint(['customer_order_id', 'customer_id'], ['customer_order.id', 'customer_order.customer_id']),
        CheckConstraint("(kind = 'order' AND customer_order_id IS NOT NULL AND customer_id IS NOT NULL) OR (kind = 'stock' AND customer_order_id IS NULL AND customer_id IS NULL)", name='ck_plan_source'),
        UniqueConstraint("plan_no", name="uq_production_plan_no"),
        UniqueConstraint("id", "customer_id", name="uq_production_plan_customer"),
        CheckConstraint("revision > 0", name="ck_production_plan_revision"),
        CheckConstraint(
            "status IN ('draft', 'confirmed', 'cancelled', 'completed')",
            name="ck_production_plan_status",
        ),
        CheckConstraint(
            "(status IN ('confirmed', 'completed') AND confirmed_at IS NOT NULL "
            "AND confirmed_by IS NOT NULL) OR status IN ('draft', 'cancelled')",
            name="ck_production_plan_confirmation",
        ),
        CheckConstraint(
            "(status = 'completed' AND completed_at IS NOT NULL AND completed_by IS NOT NULL) "
            "OR (status <> 'completed' AND completed_at IS NULL AND completed_by IS NULL)",
            name="ck_production_plan_completion",
        ),
        Index("idx_production_plan_customer", "customer_id"),
        Index("idx_production_plan_source", "customer_order_id", "id"),
        Index("idx_production_plan_status", "status", "id"),
        Index("idx_production_plan_updated", text("updated_at DESC"), text("id DESC")),
    )

    id: Mapped[int] = mapped_column(BigInteger, Sequence('production_plan_id_seq'), primary_key=True)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    customer_order_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    customer_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("customer.id"), nullable=True)
    plan_no: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="draft")
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    confirmed_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    confirmed_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    completed_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    updated_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))


class ProductionPlanItem(Base):
    __tablename__ = "production_plan_item"
    __table_args__ = (
        ForeignKeyConstraint(["production_plan_id"], ["production_plan.id"],
            name="fk_production_plan_item_plan", ondelete="CASCADE"),
        ForeignKeyConstraint(["product_id", "customer_id"], ["product.id", "product.customer_id"], name="fk_production_plan_item_product"),
        ForeignKeyConstraint(["product_id", "version"], ["product_version.product_id", "product_version.version"], name="fk_production_plan_item_version"),
        ForeignKeyConstraint(['production_plan_id', 'customer_order_id'], ['production_plan.id', 'production_plan.customer_order_id']),
        ForeignKeyConstraint(['customer_order_id', 'customer_order_item_id'],
            ['customer_order_item.order_id', 'customer_order_item.id'], name='fk_production_plan_item_order_line'),
        ForeignKeyConstraint(['customer_order_id', 'customer_id'], ['customer_order.id', 'customer_order.customer_id'],
            name='fk_plan_item_order_customer'),
        UniqueConstraint('production_plan_id', 'plan_item_id', 'product_id', name='uq_plan_item_product'),
        UniqueConstraint('production_plan_id', 'product_id', 'version', name='uq_plan_item_product_version'),
        CheckConstraint('(customer_order_id IS NULL) = (customer_order_item_id IS NULL)', name='ck_plan_item_order_line'),
        CheckConstraint("version > 0", name="ck_plan_item_version"),
        CheckConstraint("jsonb_typeof(preparation_parts) = 'array'", name='ck_plan_item_preparation_parts'),
        CheckConstraint("customer_order_id IS NULL OR preparation_parts = '[]'::jsonb", name='ck_plan_item_order_without_preparation'),
        CheckConstraint("freeze_note IS NULL OR (length(freeze_note) <= 1000 AND freeze_note ~ '[^[:space:]]')", name="ck_plan_item_freeze_note"),
        CheckConstraint("plan_quantity > 0", name="ck_production_plan_item_plan_quantity"),
        Index("idx_production_plan_item_product_version", "product_id", "version"),
    )
    production_plan_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    plan_item_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    customer_order_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    customer_order_item_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    customer_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    freeze_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    plan_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    preparation_parts: Mapped[list[dict]] = mapped_column(JSON_TYPE, nullable=False, default=list, server_default=text("'[]'"))
    product: Mapped[Product] = relationship(viewonly=True, lazy="joined", innerjoin=True)
    design_version: Mapped[ProductVersion] = relationship(viewonly=True, lazy="joined", innerjoin=True)

    @property
    def product_name(self) -> str:
        return self.product.product_name

    @property
    def factory_code(self) -> str:
        return self.product.factory_code

    @property
    def customer_code(self) -> str:
        return self.product.customer_code

    @property
    def version_value(self) -> str:
        return self.design_version.value



class PlanProductRoute(Base):
    __tablename__ = "plan_product_route"
    __table_args__ = (
        ForeignKeyConstraint(["production_plan_id", "plan_item_id", "product_id"],
            ["production_plan_item.production_plan_id", "production_plan_item.plan_item_id", "production_plan_item.product_id"],
            name="fk_plan_product_route_item", ondelete="CASCADE"),
        CheckConstraint("unit_requirement > 0", name="ck_plan_product_route_quantity"),
        Index("idx_plan_product_route_department", "department_code", "production_plan_id", "product_id"),
        ForeignKeyConstraint(["execution_target_code", "department_code"],
            ["production_execution_target.code", "production_execution_target.operation_code"], name="fk_plan_product_route_target"),
        Index("idx_plan_product_route_target", "execution_target_code", "production_plan_id", "product_id"),
    )
    production_plan_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    plan_item_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    product_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    material_node_id: Mapped[str] = mapped_column(Text, primary_key=True)
    department_node_id: Mapped[str] = mapped_column(Text, primary_key=True)
    department_code: Mapped[str] = mapped_column(Text, ForeignKey("production_operation.code"), nullable=False)
    execution_target_code: Mapped[str] = mapped_column(Text, nullable=False)
    part_no: Mapped[str] = mapped_column(Text, nullable=False)
    part_name: Mapped[str] = mapped_column(Text, nullable=False)
    unit_requirement: Mapped[int] = mapped_column(Integer, nullable=False)


class DepartmentWorkOrder(Base):
    __tablename__ = "department_work_order"
    __table_args__ = (
        ForeignKeyConstraint(
            ["production_plan_id", "plan_item_id", "product_id"],
            ["production_plan_item.production_plan_id", "production_plan_item.plan_item_id", "production_plan_item.product_id"],
            name="fk_department_work_order_plan",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["production_plan_id", "plan_item_id", "material_node_id", "department_node_id"],
            ["plan_product_route.production_plan_id", "plan_product_route.plan_item_id", "plan_product_route.material_node_id", "plan_product_route.department_node_id"],
            name="fk_department_work_order_route",
        ),
        UniqueConstraint("production_plan_id", "plan_item_id", "material_node_id", "department_node_id", name="uq_department_work_order_plan_route"),
        CheckConstraint("plan_quantity >= 0", name="ck_department_work_order_quantity"),
        CheckConstraint("schedule_revision > 0", name="ck_department_work_order_schedule_revision"),
        Index("idx_department_work_order_route", "product_id", "material_node_id", "department_node_id"),
        Index("idx_department_work_order_product", "product_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    production_plan_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    plan_item_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    product_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    material_node_id: Mapped[str] = mapped_column(Text, nullable=False)
    department_node_id: Mapped[str] = mapped_column(Text, nullable=False)
    plan_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    scheduled_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    schedule_revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))


class WorkshopAssignment(Base):
    __tablename__ = 'workshop_assignment'
    __table_args__ = (
        UniqueConstraint('request_id', name='uq_workshop_assignment_request'),
        UniqueConstraint('id', 'work_order_id', name='uq_workshop_assignment_order'),
        CheckConstraint('quantity > 0 AND quantity <= 9007199254740991', name='ck_workshop_assignment_quantity'),
        CheckConstraint("length(btrim(worker_name)) BETWEEN 1 AND 100 AND length(btrim(process_name)) BETWEEN 1 AND 100", name='ck_workshop_assignment_names'),
        Index('idx_workshop_assignment_order', 'work_order_id', 'id'),
        Index('idx_workshop_assignment_receipt', 'qc_receipt_id', 'id', postgresql_where=text('qc_receipt_id IS NOT NULL')),
        Index('idx_workshop_assignment_worker', 'worker_id', 'id'),
        ForeignKeyConstraint(['qc_receipt_id', 'work_order_id'], ['qc_receipt.id', 'qc_receipt.work_order_id'], name='fk_workshop_assignment_receipt'),
        ForeignKeyConstraint(['worker_id', 'workshop_code'], ['workshop_worker.id', 'workshop_worker.workshop_code'], name='fk_workshop_assignment_worker'),
        ForeignKeyConstraint(['process_id', 'workshop_code'], ['workshop_process.id', 'workshop_process.workshop_code'], name='fk_workshop_assignment_process'),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    work_order_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('department_work_order.id'), nullable=False)
    workshop_code: Mapped[str] = mapped_column(Text, ForeignKey('production_workshop.code'), nullable=False)
    worker_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    process_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    qc_receipt_id: Mapped[int | None] = mapped_column(BigInteger)
    worker_name: Mapped[str] = mapped_column(Text, nullable=False)
    process_name: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    request_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    actor_user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('users.id'), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=text('CURRENT_TIMESTAMP'))
    revoked_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    revoked_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('users.id'), nullable=True)
    revoke_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class DepartmentWorkOrderMovement(Base):
    __tablename__ = "department_work_order_movement"
    __table_args__ = (
        ForeignKeyConstraint(['assignment_id', 'work_order_id'], ['workshop_assignment.id', 'workshop_assignment.work_order_id'], name='fk_movement_assignment_order'),
        CheckConstraint("processing_status IS NULL OR (direction = 'issue' AND quality_status = 'good' AND length(processing_status) <= 100 AND processing_status ~ '[^[:space:]]')", name='ck_movement_processing'),
        CheckConstraint("output_material_node_id IS NULL OR (direction = 'issue' AND freeze_to_warehouse AND quality_status = 'good' AND assignment_id IS NULL)", name='ck_movement_component_transfer'),
        CheckConstraint("NOT freeze_to_warehouse OR (direction = 'issue' AND document_type = 'normal' AND processing_status IS NOT NULL)", name="ck_movement_frozen_transfer"),
        CheckConstraint("assignment_id IS NULL OR (direction = 'issue' AND quality_status = 'good')", name='ck_movement_assignment_issue'),
        Index('idx_movement_assignment', 'assignment_id', 'id'),
        CheckConstraint("quality_status IN ('good', 'scrap') AND (quality_status = 'good' OR direction = 'issue')", name='ck_movement_quality_status'),
        CheckConstraint("(document_type = 'normal' AND worker_id IS NULL AND process_id IS NULL) OR (document_type = 'piecework' AND worker_id IS NOT NULL)", name='ck_movement_grinding_refs'),
        CheckConstraint("(process_id IS NULL AND piecework_process = '') OR (process_id IS NOT NULL AND piecework_process <> '')", name='ck_movement_process_ref'),
        CheckConstraint("(document_type = 'normal' AND piecework_process = '') OR (document_type = 'piecework' AND length(btrim(piecework_process)) <= 100)", name='ck_movement_piecework_process'),
        CheckConstraint("(document_type = 'normal' AND worker_name = '') OR (document_type = 'piecework' AND direction = 'issue' AND length(worker_name) BETWEEN 1 AND 100 AND worker_name ~ '[^[:space:]]')", name="ck_movement_piecework"),
        UniqueConstraint("work_order_id", "request_id", name="uq_department_movement_request"),
        CheckConstraint("direction IN ('receipt', 'issue')", name="ck_department_movement_direction"),
        CheckConstraint("quantity > 0 AND quantity <= 9007199254740991", name="ck_department_movement_quantity"),
        Index("idx_department_movement_order", "work_order_id", "created_at", "id"),
        Index("idx_department_movement_actor", "actor_user_id"),
        Index('idx_movement_piecework_worker', 'worker_id', 'id', postgresql_where=text("document_type = 'piecework'")),
        Index('idx_movement_frozen', 'id', postgresql_where=text("freeze_to_warehouse AND revoked_at IS NULL")),
        Index("uq_department_movement_ticket", "ticket_id", unique=True, postgresql_where=text("revoked_at IS NULL")),
        Index("uq_department_movement_warehouse_pick", "warehouse_pick_id", unique=True, postgresql_where=text("revoked_at IS NULL")),
        CheckConstraint("(direction = 'issue' AND receipt_source IS NULL AND ticket_id IS NULL AND input_material_node_id IS NULL) OR "
                        "(direction = 'receipt' AND receipt_source IS NOT NULL AND input_material_node_id IS NOT NULL AND "
                        "((receipt_source = 'ticket' AND ticket_id IS NOT NULL) OR (receipt_source = 'warehouse' AND ticket_id IS NULL)))",
                        name="ck_department_movement_source"),
        CheckConstraint("(warehouse_pick_id IS NOT NULL) = (receipt_source IS NOT DISTINCT FROM 'warehouse')", name="ck_department_movement_warehouse_pick"),
    )

    worker_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('workshop_worker.id'), nullable=True)
    process_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('workshop_process.id'), nullable=True)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    revoked_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    revoked_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('users.id'), nullable=True)
    revoke_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    assignment_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    output_material_node_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    processing_status: Mapped[str | None] = mapped_column(Text, nullable=True)
    freeze_to_warehouse: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text('false'))
    source_department_code: Mapped[str | None] = mapped_column(Text, ForeignKey('production_operation.code'), nullable=True)
    quality_status: Mapped[str] = mapped_column(Text, nullable=False, default='good', server_default=text("'good'"))
    document_type: Mapped[str] = mapped_column(Text, nullable=False, default='normal', server_default=text("'normal'"))
    worker_name: Mapped[str] = mapped_column(Text, nullable=False, default='', server_default=text("''"))
    piecework_process: Mapped[str] = mapped_column(Text, nullable=False, default='', server_default=text("''"))
    work_order_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("department_work_order.id"), nullable=False)
    direction: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    request_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    actor_user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    receipt_source: Mapped[str | None] = mapped_column(Text, nullable=True)
    ticket_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("department_handoff_ticket.id"), nullable=True)
    warehouse_pick_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("warehouse_pick.id", name="fk_department_movement_warehouse_pick", use_alter=True), nullable=True)
    input_material_node_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))


class DepartmentMovementReceiptLink(Base):
    __tablename__ = "department_movement_receipt_link"
    issue_movement_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("department_work_order_movement.id"), primary_key=True)
    receipt_movement_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("department_work_order_movement.id"), primary_key=True)
    __table_args__ = (Index("idx_movement_link_receipt", "receipt_movement_id"),)


class QcReceipt(Base):
    __tablename__ = 'qc_receipt'
    __table_args__ = (
        UniqueConstraint('id', 'work_order_id', name='uq_qc_receipt_order'),
        CheckConstraint('quantity > 0 AND quantity <= 9007199254740991', name='ck_qc_receipt_quantity'),
        UniqueConstraint('request_id', name='uq_qc_receipt_request'),
        Index('idx_qc_receipt_order', 'work_order_id', 'id'),
        Index('idx_qc_receipt_parent', 'handoff_id', 'id'),
        Index('uq_qc_receipt_source', 'handoff_id', unique=True, postgresql_where=text('revoked_at IS NULL')),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    handoff_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('department_handoff_ticket.id'), nullable=False)
    work_order_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('department_work_order.id'), nullable=False)
    quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    request_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    actor_user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('users.id'), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=text('CURRENT_TIMESTAMP'))
    revoked_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    revoked_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('users.id'), nullable=True)
    revoke_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class QcInspection(Base):
    """Source columns are immutable, assignment-derived projections for batch history."""
    assignment_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    __tablename__ = "qc_inspection"
    __table_args__ = (
        Index("idx_qc_inspection_source_ticket_id", "source_ticket_id", "id", postgresql_where=text("revoked_at IS NULL AND source_ticket_id IS NOT NULL")),
        Index("idx_qc_inspection_source_return_id", "source_return_id", "id", postgresql_where=text("revoked_at IS NULL AND source_return_id IS NOT NULL")),
        Index("idx_qc_inspection_source_pick_id", "source_pick_id", "id", postgresql_where=text("revoked_at IS NULL AND source_pick_id IS NOT NULL")),
        ForeignKeyConstraint(['assignment_id', 'work_order_id'], ['workshop_assignment.id', 'workshop_assignment.work_order_id'], name='fk_qc_inspection_assignment_order'),
        CheckConstraint("repair_worker_id IS NULL OR (repair_kind = 'original' AND btrim(repair_worker_name) <> '')", name='ck_qc_repair_worker'),
        CheckConstraint("(rework_quantity = 0 AND repair_kind IS NULL AND repair_worker_name = '') OR (rework_quantity > 0 AND repair_kind IS NOT NULL AND repair_kind IN ('original', 'cross') AND (repair_kind = 'original' OR repair_worker_name = ''))", name="ck_qc_repair_kind"),
        Index("uq_qc_inspection_assignment", "assignment_id", unique=True, postgresql_where=text("revoked_at IS NULL")),
        UniqueConstraint("request_id", name="uq_qc_inspection_request"),
        CheckConstraint("(CASE WHEN source_ticket_id IS NULL THEN 0 ELSE 1 END + CASE WHEN source_return_id IS NULL THEN 0 ELSE 1 END + CASE WHEN source_pick_id IS NULL THEN 0 ELSE 1 END) = 1", name="ck_qc_inspection_source"),
        CheckConstraint("good_quantity >= 0 AND scrap_quantity >= 0 AND rework_quantity >= 0 AND lost_quantity >= 0 AND good_quantity + scrap_quantity + rework_quantity + lost_quantity BETWEEN 1 AND 9007199254740991", name="ck_qc_inspection_quantities"),
        CheckConstraint("(rework_quantity > 0) = (repair_department_code IS NOT NULL)", name="ck_qc_inspection_repair"),
        CheckConstraint("repair_department_code IS NULL OR repair_department_code <> 'qc'", name="ck_qc_repair_department"),
        CheckConstraint("(scrap_quantity = 0 AND rework_quantity = 0 AND lost_quantity = 0) OR note ~ '[^[:space:]]'", name="ck_qc_inspection_note"),
        Index("idx_qc_inspection_order", "work_order_id", "id"),
        Index("idx_qc_inspection_repair", "repair_department_code", "id"),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    revoked_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    revoked_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('users.id'), nullable=True)
    revoke_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    work_order_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("department_work_order.id"), nullable=False)
    source_ticket_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("department_handoff_ticket.id"), nullable=True)
    source_return_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("qc_rework_event.id", name="fk_qc_inspection_return", use_alter=True), nullable=True)
    source_pick_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("warehouse_pick.id", name="fk_qc_inspection_pick", use_alter=True), nullable=True)
    good_quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    lost_quantity: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default=text('0'))
    scrap_quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    rework_quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    repair_department_code: Mapped[str | None] = mapped_column(Text, ForeignKey("production_operation.code"), nullable=True)
    repair_kind: Mapped[str | None] = mapped_column(Text, nullable=True)
    repair_worker_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('workshop_worker.id'), nullable=True)
    repair_worker_name: Mapped[str] = mapped_column(Text, nullable=False, default='', server_default=text("''"))
    request_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    actor_user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))


class QcRepairCase(Base):
    __tablename__ = "qc_repair_case"
    __table_args__ = (UniqueConstraint("inspection_id", name="uq_qc_rework_inspection"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    inspection_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("qc_inspection.id"), nullable=False)


class QcReworkEvent(Base):
    __tablename__ = "qc_rework_event"
    __table_args__ = (
        CheckConstraint("(worker_id IS NULL AND worker_name = '') OR (action = 'return' AND worker_id IS NOT NULL AND worker_name <> '')", name='ck_rework_worker_ref'),
        Index('idx_rework_worker', 'worker_id', 'id', postgresql_where=text("action = 'return' AND worker_id IS NOT NULL AND revoked_at IS NULL")),
        CheckConstraint("length(worker_name) <= 100 AND (action = 'return' OR worker_name = '')", name="ck_rework_worker"),
        Index("uq_qc_rework_event_action", "ticket_id", "action", unique=True, postgresql_where=text("revoked_at IS NULL")),
        UniqueConstraint("request_id", name="uq_qc_rework_event_request"),
        CheckConstraint("action IN ('receive', 'return')", name="ck_qc_rework_event_action"),
        CheckConstraint("quantity > 0 AND quantity <= 9007199254740991", name="ck_qc_rework_event_quantity"),
        CheckConstraint("repaired_quantity >= 0 AND unrepaired_quantity >= 0 AND ((action = 'receive' AND repaired_quantity = 0 AND unrepaired_quantity = 0) OR (action = 'return' AND repaired_quantity + unrepaired_quantity = quantity))", name="ck_qc_rework_event_result"),
    )
    worker_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('workshop_worker.id'), nullable=True)
    worker_name: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    revoked_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    revoked_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('users.id'), nullable=True)
    revoke_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    ticket_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("qc_repair_case.id"), nullable=False)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    repaired_quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    unrepaired_quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    request_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    actor_user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))


class WarehouseLot(Base):
    __tablename__ = 'warehouse_lot'
    __table_args__ = (
        CheckConstraint("version > 0 AND length(btrim(version_value)) BETWEEN 1 AND 100", name='ck_warehouse_lot_version_label'),
        UniqueConstraint('id', 'product_id', name='uq_warehouse_lot_product'),
        ForeignKeyConstraint(['product_id', 'version'], ['product_version.product_id', 'product_version.version'], name='fk_warehouse_lot_version'),
        CheckConstraint("stock_location <> 'transit' OR (completed_material_node_id IS NOT NULL AND completed_department_node_id IS NOT NULL)", name='ck_warehouse_lot_checkpoint'),
        Index('idx_warehouse_lot_finished', 'product_id', 'version', 'material_key', 'id', postgresql_where=text("stock_location = 'finished'")),
        CheckConstraint("request_id IS NULL OR (stock_location = 'finished' AND source_department_code IS NULL AND processing_status IS NULL) OR (stock_location <> 'finished' AND source_department_code IS NOT NULL AND processing_status IS NOT NULL AND processing_status ~ '[^[:space:]]')", name='ck_warehouse_lot_manual_processing'),
        CheckConstraint("stock_location IN ('transit', 'finished', 'scrap')", name='ck_warehouse_lot_location'),
        Index('uq_warehouse_cleanup', 'cleanup_handoff_id', unique=True, postgresql_where=text('revoked_at IS NULL AND cleanup_handoff_id IS NOT NULL')),
        UniqueConstraint('scrap_issue_id', name='uq_warehouse_lot_scrap_issue'),
        CheckConstraint("(cleanup_handoff_id IS NULL AND ((num_nonnulls(receipt_movement_id, purchase_receipt_id, scrap_issue_id, frozen_issue_id) = 1 AND warehouse_order_id IS NOT NULL AND (request_id IS NOT NULL) = (frozen_issue_id IS NOT NULL)) OR (num_nonnulls(receipt_movement_id, purchase_receipt_id, scrap_issue_id, frozen_issue_id) = 0 AND warehouse_order_id IS NULL AND request_id IS NOT NULL AND actor_user_id IS NOT NULL AND note ~ '[^[:space:]]' AND product_label <> '' AND material_label <> ''))) OR (cleanup_handoff_id IS NOT NULL AND warehouse_order_id IS NOT NULL AND num_nonnulls(receipt_movement_id, purchase_receipt_id, scrap_issue_id, frozen_issue_id) = 0 AND request_id IS NOT NULL AND actor_user_id IS NOT NULL AND source_department_code IS NOT NULL AND processing_status ~ '[^[:space:]]')", name='ck_warehouse_lot_origin'),
        Index('uq_warehouse_lot_frozen_issue', 'frozen_issue_id', unique=True, postgresql_where=text("revoked_at IS NULL AND frozen_issue_id IS NOT NULL")),
        UniqueConstraint('receipt_movement_id', name='uq_warehouse_lot_receipt'),
        UniqueConstraint('purchase_receipt_id', name='uq_warehouse_lot_purchase_receipt'),
        CheckConstraint('quantity > 0 AND quantity <= 9007199254740991', name='ck_warehouse_lot_quantity'),
        Index('idx_warehouse_lot_pool', 'product_id', 'material_key', 'stock_location', 'id'),
    )
    revoked_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    revoked_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('users.id'), nullable=True)
    revoke_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    request_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True, unique=True)
    actor_user_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('users.id'), nullable=True)
    note: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    product_label: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    material_label: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    source_department_code: Mapped[str | None] = mapped_column(Text, ForeignKey("production_operation.code"), nullable=True)
    processing_status: Mapped[str | None] = mapped_column(Text, nullable=True)
    stock_location: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'transit'"))
    cleanup_handoff_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('department_handoff_ticket.id'), nullable=True)
    scrap_issue_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('department_work_order_movement.id'), nullable=True)
    frozen_issue_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('department_work_order_movement.id'), nullable=True)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    version_value: Mapped[str] = mapped_column(Text, nullable=False)
    completed_material_node_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    completed_department_node_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    completed_department_code: Mapped[str | None] = mapped_column(Text, ForeignKey('production_operation.code'), nullable=True)
    warehouse_order_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('department_work_order.id'), nullable=True)
    purchase_receipt_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('purchase_receipt.id', name='fk_warehouse_lot_purchase_receipt', use_alter=True), nullable=True)
    receipt_movement_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('department_work_order_movement.id'), nullable=True)
    product_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('product.id'), nullable=False)
    material_key: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=text('CURRENT_TIMESTAMP'))


class WarehousePick(Base):
    __tablename__ = 'warehouse_pick'
    __table_args__ = (
        CheckConstraint('handoff_quantity > 0 AND source_units_per_item > 0 AND quantity::numeric = handoff_quantity::numeric * source_units_per_item', name='ck_warehouse_pick_handoff'),
        UniqueConstraint('request_id', name='uq_warehouse_pick_request'),
        CheckConstraint('quantity > 0 AND quantity <= 9007199254740991', name='ck_warehouse_pick_quantity'),
        Index('idx_warehouse_pick_target', 'target_order_id', 'id'),
    )
    handoff_quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    source_units_per_item: Mapped[int] = mapped_column(Integer, nullable=False)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    revoked_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    revoked_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('users.id'), nullable=True)
    revoke_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    target_order_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('department_work_order.id'), nullable=False)
    frozen_lot_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('warehouse_lot.id'), nullable=True)
    route_warehouse_order_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('department_work_order.id'), nullable=False)
    product_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('product.id'), nullable=False)
    material_key: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    request_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    actor_user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('users.id'), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=text('CURRENT_TIMESTAMP'))


class WarehouseAllocation(Base):
    __tablename__ = 'warehouse_allocation'
    __table_args__ = (
        CheckConstraint('quantity > 0 AND quantity <= 9007199254740991', name='ck_warehouse_allocation_quantity'),
        Index('idx_warehouse_allocation_lot', 'lot_id'),
        UniqueConstraint('pick_id', 'lot_id', name='uq_allocation_pick_lot'),
        UniqueConstraint('issue_movement_id', 'lot_id', name='uq_allocation_issue_lot'),
        CheckConstraint('(pick_id IS NULL) <> (issue_movement_id IS NULL)', name='ck_allocation_source'),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    pick_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('warehouse_pick.id'), nullable=True)
    issue_movement_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('department_work_order_movement.id'), nullable=True)
    lot_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('warehouse_lot.id'), nullable=False)
    quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)


class HandoffStockAllocation(Base):
    __tablename__ = 'handoff_stock_allocation'
    __table_args__ = (
        ForeignKeyConstraint(['lot_id', 'product_id'], ['warehouse_lot.id', 'warehouse_lot.product_id'], name='fk_handoff_allocation_lot'),
        CheckConstraint('quantity > 0 AND quantity <= 9007199254740991', name='ck_handoff_allocation_quantity'),
        Index('idx_handoff_allocation_lot', 'lot_id'),
    )
    handoff_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('department_handoff_ticket.id', ondelete='CASCADE'), primary_key=True)
    lot_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    product_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    customer_order_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('customer_order.id'), nullable=True)
    quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)


class MaterialRequest(Base):
    __tablename__ = 'material_request'
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'ticketed', 'rejected', 'cancelled')", name='ck_material_request_status'),
        CheckConstraint('quantity > 0 AND quantity <= 9007199254740991', name='ck_material_request_quantity'),
        CheckConstraint('revision > 0', name='ck_material_request_revision'),
        CheckConstraint("jsonb_typeof(stock_group) = 'object' AND stock_group ? 'key'", name='ck_material_request_stock_group'),
        CheckConstraint("(status = 'ticketed') = (handoff_id IS NOT NULL)", name='ck_material_request_handoff'),
        CheckConstraint("(status = 'pending' AND handled_at IS NULL AND handled_by IS NULL) OR (status <> 'pending' AND handled_at IS NOT NULL AND handled_by IS NOT NULL)", name='ck_material_request_handled'),
        UniqueConstraint('request_id', name='uq_material_request_uuid'),
        UniqueConstraint('handoff_id', name='uq_material_request_handoff'),
        Index('idx_material_request_status', 'status', 'id'),
        Index('idx_material_request_order', 'work_order_id', 'status'),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    work_order_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('department_work_order.id', ondelete='CASCADE'), nullable=False)
    warehouse_order_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('department_work_order.id', ondelete='CASCADE'), nullable=False)
    stock_group: Mapped[dict] = mapped_column(JSON_TYPE, nullable=False)
    quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False, default='', server_default=text("''"))
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'pending'"))
    revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('1'))
    request_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    actor_user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('users.id'), nullable=False)
    department_code: Mapped[str] = mapped_column(Text, ForeignKey('production_department.code'), nullable=False)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False, server_default=text('CURRENT_TIMESTAMP'))
    handled_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)
    handled_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('users.id'), nullable=True)
    handling_note: Mapped[str] = mapped_column(Text, nullable=False, default='', server_default=text("''"))
    handoff_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey('department_handoff_ticket.id'), nullable=True)
