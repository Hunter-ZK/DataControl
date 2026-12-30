"""A reusable decision references published metadata. No report values or executable queries."""
from datetime import date, datetime

from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.models import Base


class MetricCase(Base):
    __tablename__ = "biz_metric_case"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(36))
    department_id: Mapped[str] = mapped_column(String(36))
    author_id: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))
    request_id: Mapped[str] = mapped_column(String(36))
    source_id: Mapped[str | None] = mapped_column(ForeignKey("biz_metric_case.id"))
    version_id: Mapped[str] = mapped_column(ForeignKey("biz_scoped_metric_version.id"))
    period: Mapped[date]
    title: Mapped[str] = mapped_column(String(120))
    proposal: Mapped[str] = mapped_column(Text)
    method: Mapped[str] = mapped_column(String(12))
    status: Mapped[str] = mapped_column(String(12))
    revision: Mapped[int]
    reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("sys_user.id"))
    events: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime]
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "department_id"], ["sys_department.tenant_id", "sys_department.id"]),
        UniqueConstraint("tenant_id", "author_id", "request_id"),
        CheckConstraint("author_id <> reviewer_id AND revision > 0"),
        CheckConstraint("status IN ('PENDING', 'APPROVED', 'RETURNED', 'RETIRED')"),
        CheckConstraint("method IN ('DIRECT', 'AGGREGATE')"),
        Index("ix_metric_case_queue", "tenant_id", "department_id", "status", "updated_at"),
        Index("ix_metric_case_version", "version_id"),
    )
