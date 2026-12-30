"""Department-owned, independently versioned standards, code lists and reporting rules."""
from datetime import date, datetime
from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.models import Base


class ReferenceVersion(Base):
    __tablename__ = "biz_reference_version"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(36))
    department_id: Mapped[str] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(16))
    code: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(200))
    domain: Mapped[str] = mapped_column(String(128))
    version: Mapped[int]
    revision: Mapped[int]
    status: Mapped[str] = mapped_column(String(16))
    valid_from: Mapped[date]
    valid_to: Mapped[date | None]
    retirement: Mapped[bool]
    spec: Mapped[str] = mapped_column(Text)
    search_text: Mapped[str] = mapped_column(Text)
    author_id: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))
    reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("sys_user.id"))
    publisher_id: Mapped[int | None] = mapped_column(ForeignKey("sys_user.id"))
    review_note: Mapped[str] = mapped_column(Text)
    published_at: Mapped[datetime | None]
    events: Mapped[str] = mapped_column(Text)
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "department_id"], ["sys_department.tenant_id", "sys_department.id"]),
        UniqueConstraint("tenant_id", "department_id", "kind", "code", "version"),
        Index("ix_reference_timeline", "tenant_id", "department_id", "kind", "code", "valid_from"),
        CheckConstraint("kind IN ('standards','codes','definitions')"),
        CheckConstraint("revision > 0 AND version > 0 AND (valid_to IS NULL OR valid_to > valid_from)"),
        CheckConstraint("author_id <> reviewer_id AND publisher_id <> author_id AND publisher_id <> reviewer_id"),
        CheckConstraint("status IN ('DRAFT','PENDING_REVIEW','APPROVED','REJECTED','PUBLISHED')"),
        CheckConstraint("status <> 'PUBLISHED' OR (reviewer_id IS NOT NULL AND publisher_id IS NOT NULL "
                        "AND published_at IS NOT NULL)"),
    )
