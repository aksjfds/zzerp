from database import Base
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column


class GrindingWorker(Base):
    __tablename__ = 'grinding_worker'
    __table_args__ = (UniqueConstraint('name', name='uq_grinding_worker_name'),
        CheckConstraint("length(name) BETWEEN 1 AND 100 AND name ~ '[^[:space:]]'", name='ck_grinding_worker_name'))
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('true'))


class GrindingProcess(Base):
    __tablename__ = 'grinding_process'
    __table_args__ = (UniqueConstraint('name', name='uq_grinding_process_name'),
        CheckConstraint("length(name) BETWEEN 1 AND 100 AND name ~ '[^[:space:]]'", name='ck_grinding_process_name'))
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('true'))
