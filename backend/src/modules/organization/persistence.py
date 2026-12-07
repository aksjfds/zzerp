from sqlalchemy import BigInteger, Boolean, CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


class ProductionDepartment(Base):
    __tablename__ = "production_department"
    __table_args__ = (UniqueConstraint("name", name="uq_production_department_name"),)

    code: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)


class ProductionOperation(Base):
    __tablename__ = "production_operation"
    __table_args__ = (UniqueConstraint("code", "department_code", name="uq_production_operation_department"),)

    code: Mapped[str] = mapped_column(Text, primary_key=True)
    department_code: Mapped[str] = mapped_column(Text, ForeignKey("production_department.code"), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)


class ProductionGroup(Base):
    __tablename__ = "production_group"
    __table_args__ = (
        UniqueConstraint("code", "department_code", name="uq_production_group_department"),
        UniqueConstraint("department_code", "name", name="uq_production_group_name"),
    )
    code: Mapped[str] = mapped_column(Text, primary_key=True)
    department_code: Mapped[str] = mapped_column(Text, ForeignKey("production_department.code"), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)


class ProductionWorkshop(Base):
    __tablename__ = "production_workshop"
    __table_args__ = (
        UniqueConstraint("code", "department_code", name="uq_production_workshop_department"),
        UniqueConstraint("department_code", "name", name="uq_production_workshop_department_name"),
        ForeignKeyConstraint(
            ["group_code", "department_code"],
            ["production_group.code", "production_group.department_code"],
            name="fk_production_workshop_group",
        ),
        CheckConstraint("kind IN ('workshop', 'area', 'inspection') AND (group_code IS NULL OR kind = 'workshop')", name="ck_production_workshop_kind"),
    )

    code: Mapped[str] = mapped_column(Text, primary_key=True)
    department_code: Mapped[str] = mapped_column(Text, ForeignKey("production_department.code"), nullable=False)
    group_code: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    name: Mapped[str] = mapped_column(Text, nullable=False)


class ExecutionTarget(Base):
    __tablename__ = "production_execution_target"
    __table_args__ = (
        UniqueConstraint("code", "department_code", name="uq_execution_target_department"),
        UniqueConstraint("code", "operation_code", name="uq_execution_target_operation"),
        UniqueConstraint("operation_code", "inspection_type", name="uq_execution_target_inspection"),
        ForeignKeyConstraint(["operation_code", "department_code"], ["production_operation.code", "production_operation.department_code"], name="fk_execution_target_operation"),
        ForeignKeyConstraint(["group_code", "department_code"], ["production_group.code", "production_group.department_code"], name="fk_execution_target_group"),
        ForeignKeyConstraint(["workshop_code", "department_code"], ["production_workshop.code", "production_workshop.department_code"], name="fk_execution_target_workshop"),
        CheckConstraint("group_code IS NULL OR workshop_code IS NULL", name="ck_execution_target_place"),
        CheckConstraint("(operation_code = 'qc') = (inspection_type IS NOT NULL) AND (inspection_type IS NULL OR (inspection_type IN ('IQC', 'IPQC', 'FQC', 'OQC', '线检') AND workshop_code IS NOT NULL))", name="ck_execution_target_inspection"),
        Index("uq_execution_target_ordinary", "operation_code", unique=True, postgresql_where=text("inspection_type IS NULL")),
    )
    code: Mapped[str] = mapped_column(Text, primary_key=True)
    operation_code: Mapped[str] = mapped_column(Text, nullable=False)
    department_code: Mapped[str] = mapped_column(Text, nullable=False)
    group_code: Mapped[str | None] = mapped_column(Text)
    workshop_code: Mapped[str | None] = mapped_column(Text)
    inspection_type: Mapped[str | None] = mapped_column(Text)


class WorkshopWorker(Base):
    __tablename__ = "workshop_worker"
    __table_args__ = (
        UniqueConstraint("workshop_code", "name", name="uq_workshop_worker_name"),
        UniqueConstraint("id", "workshop_code", name="uq_workshop_worker_place"),
        CheckConstraint("length(name) BETWEEN 1 AND 100 AND name ~ '[^[:space:]]'", name="ck_workshop_worker_name"),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    workshop_code: Mapped[str] = mapped_column(Text, ForeignKey("production_workshop.code"), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))


class WorkshopProcess(Base):
    __tablename__ = "workshop_process"
    __table_args__ = (
        UniqueConstraint("workshop_code", "name", name="uq_workshop_process_name"),
        UniqueConstraint("id", "workshop_code", name="uq_workshop_process_place"),
        CheckConstraint("length(name) BETWEEN 1 AND 100 AND name ~ '[^[:space:]]'", name="ck_workshop_process_name"),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    workshop_code: Mapped[str] = mapped_column(Text, ForeignKey("production_workshop.code"), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
