"""Department-bound background work. Records share no state with the legacy queue."""
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.models import Base


class WorkItem(Base):
    __tablename__ = "sys_scoped_work"
    __table_args__ = (
        UniqueConstraint("user_id", "request_key", name="uq_work_request"),
        Index("ix_work_claim", "status", "available_at", "id"),
        Index("ix_work_limit", "tenant_id", "user_id", "status"),
        Index("ix_work_owner", "user_id", "updated_at"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))
    tenant_id: Mapped[str] = mapped_column(String(36))
    department_id: Mapped[str] = mapped_column(String(36))
    dataset_id: Mapped[str] = mapped_column(String(32))
    request_key: Mapped[str] = mapped_column(String(36))
    request_hash: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(24))
    question: Mapped[str] = mapped_column(String(500))
    plan: Mapped[str] = mapped_column(Text)
    source_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(24))
    version: Mapped[int] = mapped_column(Integer)
    revision: Mapped[int] = mapped_column(Integer)
    attempt: Mapped[int] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(String(240))
    available_at: Mapped[datetime] = mapped_column(DateTime)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class WorkEvent(Base):
    __tablename__ = "sys_scoped_work_event"
    __table_args__ = (UniqueConstraint("task_id", "request_key", name="uq_work_decision"),)
    task_id: Mapped[str] = mapped_column(ForeignKey("sys_scoped_work.id"), primary_key=True)
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)
    status: Mapped[str] = mapped_column(String(24))
    message: Mapped[str] = mapped_column(String(240))
    at: Mapped[datetime] = mapped_column(DateTime)
    request_key: Mapped[str | None] = mapped_column(String(36))
    request_hash: Mapped[str | None] = mapped_column(String(64))
    note: Mapped[str | None] = mapped_column(String(500))


class WorkArtifact(Base):
    __tablename__ = "sys_scoped_work_artifact"
    task_id: Mapped[str] = mapped_column(ForeignKey("sys_scoped_work.id"), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_hash: Mapped[str] = mapped_column(String(64))
    payload: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    at: Mapped[datetime] = mapped_column(DateTime)
