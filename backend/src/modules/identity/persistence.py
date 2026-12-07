from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    TIMESTAMP,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("username", name="uq_users_username"),
        UniqueConstraint("id", "department_code", name="uq_users_id_department"),
        CheckConstraint("(role = 'production') = (department_code IS NOT NULL)", name="ck_users_production_department"),
        CheckConstraint("role IN ('production', 'engineer', 'business', 'planner', 'system_admin')", name="ck_users_role"),
        CheckConstraint("(role = 'system_admin') = is_system AND ((is_system AND position = 'administrator') OR (NOT is_system AND position IN ('supervisor', 'clerk')))", name="ck_users_position"),
        CheckConstraint("(deleted_at IS NULL OR NOT enabled) AND (NOT is_system OR enabled)", name="ck_users_status"),
        CheckConstraint("revision >= 1", name="ck_users_revision"),
        Index("idx_users_department", "department_code"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    username: Mapped[str] = mapped_column(String(50), nullable=False)
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    password_hash: Mapped[str | None] = mapped_column(Text)
    is_system: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("FALSE"),
    )
    role: Mapped[str] = mapped_column(String(50), nullable=False)
    position: Mapped[str] = mapped_column(Text, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('TRUE'))
    deleted_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('1'))
    department_code: Mapped[str | None] = mapped_column(
        Text, ForeignKey("production_department.code", name="fk_users_department"), nullable=True,
    )
    permissions: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP")
    )


Index('uq_users_active_supervisor', func.coalesce(User.department_code, User.role), unique=True,
      postgresql_where=text("enabled AND position = 'supervisor'"))
Index('uq_users_system_admin', User.role, unique=True, postgresql_where=text('is_system'))


class UserWorkshop(Base):
    __tablename__ = "user_workshop"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "department_code"], ["users.id", "users.department_code"],
            name="fk_user_workshop_user", ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["workshop_code", "department_code"], ["production_workshop.code", "production_workshop.department_code"],
            name="fk_user_workshop_workshop",
        ),
        Index("idx_user_workshop_workshop", "workshop_code"),
    )

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    workshop_code: Mapped[str] = mapped_column(Text, primary_key=True)
    department_code: Mapped[str] = mapped_column(Text, nullable=False)


class UserExecutionTarget(Base):
    __tablename__ = "user_execution_target"
    __table_args__ = (
        ForeignKeyConstraint(["user_id", "department_code"], ["users.id", "users.department_code"],
                             name="fk_user_execution_target_user", ondelete="CASCADE"),
        ForeignKeyConstraint(["target_code", "department_code"], ["production_execution_target.code", "production_execution_target.department_code"],
                             name="fk_user_execution_target_target"),
        Index("idx_user_execution_target_target", "target_code"),
    )
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    target_code: Mapped[str] = mapped_column(Text, primary_key=True)
    department_code: Mapped[str] = mapped_column(Text, nullable=False)


class UserSession(Base):
    __tablename__ = "user_sessions"
    __table_args__ = (
        Index("idx_user_sessions_idle_expires_at", "idle_expires_at"),
        Index("idx_user_sessions_user", "user_id"),
        UniqueConstraint("token_hash", name="uq_user_sessions_token_hash"),
        CheckConstraint("idle_expires_at <= expires_at", name="ck_user_sessions_idle_expiry"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    token_hash: Mapped[str] = mapped_column(Text, nullable=False)
    csrf_token: Mapped[str] = mapped_column(Text, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    idle_expires_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
