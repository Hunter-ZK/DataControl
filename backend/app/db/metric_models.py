"""Scoped metric identities and time-versioned, reviewable fixed-form result metadata."""
from datetime import date, datetime
from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.models import Base


class MetricIdentity(Base):
    __tablename__ = "biz_scoped_metric"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(36))
    department_id: Mapped[str] = mapped_column(String(36))
    code: Mapped[str] = mapped_column(String(64))
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "department_id"], ["sys_department.tenant_id", "sys_department.id"]),
        UniqueConstraint("tenant_id", "department_id", "code"),
    )


class MetricVersion(Base):
    __tablename__ = "biz_scoped_metric_version"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    metric_id: Mapped[str] = mapped_column(ForeignKey("biz_scoped_metric.id"))
    version: Mapped[int]
    revision: Mapped[int]
    status: Mapped[str] = mapped_column(String(24))
    name: Mapped[str] = mapped_column(String(200))
    topic: Mapped[str] = mapped_column(String(128))
    system_code: Mapped[str] = mapped_column(String(64), default="未分类")
    behavior: Mapped[str] = mapped_column(String(16), default="")
    search_text: Mapped[str] = mapped_column(Text, default="")
    kind: Mapped[str] = mapped_column(String(16))
    valid_from: Mapped[date]
    spec: Mapped[str] = mapped_column(Text)
    author_id: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))
    reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("sys_user.id"))
    publisher_id: Mapped[int | None] = mapped_column(ForeignKey("sys_user.id"))
    review_note: Mapped[str] = mapped_column(Text)
    published_at: Mapped[datetime | None]
    __table_args__ = (
        UniqueConstraint("metric_id", "version"),
        Index("ix_scoped_metric_timeline", "metric_id", "valid_from", "version"),
        CheckConstraint("revision > 0 AND version > 0"),
        CheckConstraint("author_id <> reviewer_id AND publisher_id <> author_id AND publisher_id <> reviewer_id"),
        CheckConstraint("status IN ('DRAFT','PENDING_REVIEW','APPROVED','REJECTED','PUBLISHED','WITHDRAWN')"),
    )


class ResultBinding(Base):
    """A frozen coordinate on an ADS result, never a warehouse value."""
    __tablename__ = "biz_metric_binding"
    version_id: Mapped[str] = mapped_column(ForeignKey("biz_scoped_metric_version.id"), primary_key=True)
    ordinal: Mapped[int] = mapped_column(primary_key=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("ast_dataset.asset_id"), index=True)
    column_id: Mapped[str] = mapped_column(ForeignKey("ast_column.asset_id"))
    table_name: Mapped[str] = mapped_column(String(180))
    column_name: Mapped[str] = mapped_column(String(128))
    field_type: Mapped[str] = mapped_column(String(128))
    report_version_id: Mapped[str | None] = mapped_column(ForeignKey("biz_report_version.id"))
    form_code: Mapped[str] = mapped_column(String(64))
    form_version: Mapped[str] = mapped_column(String(64))
    item_code: Mapped[str] = mapped_column(String(64))
    frequency: Mapped[str] = mapped_column(String(16), default="")
    grain: Mapped[str] = mapped_column(Text, default="")
    position: Mapped[str] = mapped_column(String(64))
    __table_args__ = (Index("ix_metric_form", "form_code", "form_version", "position"),)


class MetricDependency(Base):
    __tablename__ = "rel_metric_dependency"
    version_id: Mapped[str] = mapped_column(ForeignKey("biz_scoped_metric_version.id"), primary_key=True)
    input_id: Mapped[str] = mapped_column(ForeignKey("biz_scoped_metric_version.id"), primary_key=True)
    __table_args__ = (CheckConstraint("version_id <> input_id"),)


class MetricVisit(Base):
    """One authenticated reader per metric per UTC date, regardless of the selected reporting period."""
    __tablename__ = "evt_metric_visit"
    metric_id: Mapped[str] = mapped_column(ForeignKey("biz_scoped_metric.id"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("sys_user.id"), primary_key=True)
    visited_on: Mapped[date] = mapped_column(primary_key=True)
    last_viewed_at: Mapped[datetime]
    __table_args__ = (
        Index("ix_metric_visit_day", "visited_on", "metric_id"),
        Index("ix_metric_visit_recent", "user_id", "last_viewed_at"),
    )
