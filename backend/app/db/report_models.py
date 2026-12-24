"""Department-owned report coordinates and immutable published definition snapshots."""
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint, Date, DateTime, ForeignKey, ForeignKeyConstraint, Index,
    Integer, String, Text, UniqueConstraint, text,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.models import Base


class ReportItem(Base):
    """Codes identify an item within a report. The cell address belongs to its version."""
    __tablename__ = "biz_report_item"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(36))
    department_id: Mapped[str] = mapped_column(String(36))
    report_code: Mapped[str] = mapped_column(String(64))
    item_code: Mapped[str] = mapped_column(String(64))
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "department_id"], ["sys_department.tenant_id", "sys_department.id"]),
        UniqueConstraint("tenant_id", "department_id", "report_code", "item_code"),
    )


class ReportVersion(Base):
    """Effective dates are half-open. Publication and supersession timestamps are UTC."""
    __tablename__ = "biz_report_version"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    item_id: Mapped[str] = mapped_column(ForeignKey("biz_report_item.id"))
    version: Mapped[int] = mapped_column(Integer)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(24), default="DRAFT")
    topic: Mapped[str] = mapped_column(String(128))
    report_name: Mapped[str] = mapped_column(String(160))
    form_version: Mapped[str] = mapped_column(String(64))
    position: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(160))
    approved_alias: Mapped[str] = mapped_column(String(128), default="", server_default="")
    definition: Mapped[str] = mapped_column(Text)
    geography: Mapped[str] = mapped_column(String(160))
    unit: Mapped[str] = mapped_column(String(64))
    grain: Mapped[str] = mapped_column(String(160))
    aggregation: Mapped[str] = mapped_column(String(512))
    filters: Mapped[str] = mapped_column(Text, default="")
    null_policy: Mapped[str] = mapped_column(String(512), default="")
    join_contract: Mapped[str] = mapped_column(Text, default="")
    reconciliation: Mapped[str] = mapped_column(Text, default="")
    source_title: Mapped[str] = mapped_column(String(300))
    source_clause: Mapped[str] = mapped_column(Text)
    predecessor_ids: Mapped[str] = mapped_column(Text, default="[]")
    dataset_id: Mapped[str] = mapped_column(ForeignKey("ast_dataset.asset_id"))
    table_name: Mapped[str] = mapped_column(String(180))
    column_id: Mapped[str] = mapped_column(ForeignKey("ast_column.asset_id"))
    column_name: Mapped[str] = mapped_column(String(128))
    valid_from: Mapped[date] = mapped_column(Date)
    valid_to: Mapped[date | None] = mapped_column(Date)
    author_id: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))
    reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("sys_user.id"))
    publisher_id: Mapped[int | None] = mapped_column(ForeignKey("sys_user.id"))
    review_note: Mapped[str] = mapped_column(Text, default="")
    withdrawal_note: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime)
    published_at: Mapped[datetime | None] = mapped_column(DateTime)
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime)
    __table_args__ = (
        UniqueConstraint("item_id", "version"),
        CheckConstraint("valid_to IS NULL OR valid_to > valid_from"),
        CheckConstraint("version > 0 AND revision > 0"),
        CheckConstraint("status IN ('DRAFT','PENDING_REVIEW','REJECTED','APPROVED',"
                        "'PUBLISHED','SUPERSEDED','WITHDRAWN')"),
        CheckConstraint("author_id <> reviewer_id AND author_id <> publisher_id AND reviewer_id <> publisher_id"),
        CheckConstraint("status NOT IN ('PUBLISHED','SUPERSEDED','WITHDRAWN') OR "
                        "(published_at IS NOT NULL AND publisher_id IS NOT NULL AND reviewer_id IS NOT NULL)"),
        Index("ix_report_timeline", "item_id", "valid_from", "published_at"),
        Index("ix_report_asset", "dataset_id", "column_id"),
        Index("uq_report_pending", "item_id", unique=True,
              sqlite_where=text("status IN ('DRAFT','PENDING_REVIEW','REJECTED','APPROVED')"),
              postgresql_where=text("status IN ('DRAFT','PENDING_REVIEW','REJECTED','APPROVED')")),
        Index("uq_report_start", "item_id", "valid_from", unique=True,
              sqlite_where=text("status = 'PUBLISHED'"), postgresql_where=text("status = 'PUBLISHED'")),
    )


class ReportDecision(Base):
    """Append a decision for every revision, including returns for editing."""
    __tablename__ = "biz_report_decision"
    version_id: Mapped[str] = mapped_column(ForeignKey("biz_report_version.id"), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))
    action: Mapped[str] = mapped_column(String(32))
    note: Mapped[str] = mapped_column(Text, default="")
    recorded_at: Mapped[datetime] = mapped_column(DateTime)


class ReportIssue(Base):
    __tablename__ = "biz_report_issue"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("biz_report_version.id"))
    revision: Mapped[int] = mapped_column(Integer, default=1)
    reporter_id: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="OPEN")
    period: Mapped[date] = mapped_column(Date)
    resolution: Mapped[str] = mapped_column(Text, default="")
    resolved_version_id: Mapped[str | None] = mapped_column(ForeignKey("biz_report_version.id"))
    resolver_id: Mapped[int | None] = mapped_column(ForeignKey("sys_user.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)
    __table_args__ = (
        CheckConstraint("status IN ('OPEN','RESOLVED')"),
        Index("uq_report_issue_open", "version_id", "reporter_id", "period", unique=True,
              sqlite_where=text("status = 'OPEN'"), postgresql_where=text("status = 'OPEN'")),
        Index("ix_report_issue_reporter", "reporter_id", "created_at"),
    )


class ReportTransfer(Base):
    """Immutable handover chain, indexed to the revision's signed-in decision."""
    __tablename__ = "biz_report_transfer"
    version_id: Mapped[str] = mapped_column(ForeignKey("biz_report_version.id"), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    from_id: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))
    to_id: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))
    __table_args__ = (CheckConstraint("from_id <> to_id AND revision > 1"),)


class ReportIssueEvent(Base):
    """Reporter-visible notice kept alongside the existing open/resolved case."""
    __tablename__ = "biz_report_issue_event"
    issue_id: Mapped[str] = mapped_column(ForeignKey("biz_report_issue.id"), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    action: Mapped[str] = mapped_column(String(24))
    actor_id: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))
    recipient_id: Mapped[int | None] = mapped_column(ForeignKey("sys_user.id"))
    due_date: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str] = mapped_column(Text)
    clause: Mapped[str | None] = mapped_column(Text)
    review: Mapped[str | None] = mapped_column(Text)
    replacement_id: Mapped[str | None] = mapped_column(ForeignKey("biz_report_version.id"))
    recorded_at: Mapped[datetime] = mapped_column(DateTime)
    __table_args__ = (
        CheckConstraint("action IN ('ESCALATED','OBJECTED','EXPLAINED','CORRECTED')"),
        CheckConstraint("action <> 'ESCALATED' OR (recipient_id IS NOT NULL AND due_date IS NOT NULL)"),
        CheckConstraint("action <> 'EXPLAINED' OR (clause IS NOT NULL AND review IS NOT NULL)"),
        CheckConstraint("action <> 'CORRECTED' OR replacement_id IS NOT NULL"),
    )
