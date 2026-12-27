"""Additive, opt-in Agent projections. No changes to catalog ownership or role grants."""
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.models import Base


def _department():
    return ForeignKeyConstraint(["tenant_id", "department_id"], ["sys_department.tenant_id", "sys_department.id"])


def _membership():
    return ForeignKeyConstraint(["user_id", "tenant_id"], ["sys_membership.user_id", "sys_membership.tenant_id"])


class AgentToolGrant(Base):
    __tablename__ = "sys_agent_tool_grant"
    tenant_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    department_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[int] = mapped_column(primary_key=True)
    tools: Mapped[str] = mapped_column(String(256))
    expires_at: Mapped[datetime | None]
    revision: Mapped[str] = mapped_column(String(36))
    __table_args__ = (_department(), _membership())


class AgentClassification(Base):
    __tablename__ = "sys_agent_classification"
    tenant_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    department_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("ast_dataset.asset_id"), primary_key=True)
    # Empty string is the dataset itself. Other values must match a column of this dataset.
    field_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    level: Mapped[str] = mapped_column(String(16))
    revision: Mapped[str] = mapped_column(String(36))
    __table_args__ = (_department(), CheckConstraint("level IN ('unclassified','business','technical','restricted')"))


class AgentException(Base):
    __tablename__ = "sys_agent_restricted_approval"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(36))
    department_id: Mapped[str] = mapped_column(String(36))
    user_id: Mapped[int]
    dataset_id: Mapped[str] = mapped_column(String(32))
    field_id: Mapped[str] = mapped_column(String(40))
    classification_revision: Mapped[str] = mapped_column(String(36))
    expires_at: Mapped[datetime]
    author_id: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))
    reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("sys_user.id"))
    status: Mapped[str] = mapped_column(String(16))
    __table_args__ = (
        _membership(),
        ForeignKeyConstraint(["tenant_id", "department_id", "dataset_id", "field_id"],
                             ["sys_agent_classification." + k for k in ("tenant_id","department_id","dataset_id","field_id")]),
        CheckConstraint("status IN ('pending','approved','rejected','revoked')"),
        CheckConstraint("author_id <> user_id AND reviewer_id <> author_id AND reviewer_id <> user_id"),
        CheckConstraint("status <> 'approved' OR reviewer_id IS NOT NULL"),
        Index("ix_agent_restricted_scope", "tenant_id", "department_id", "user_id", "status"),
    )


class AgentProfileVersion(Base):
    __tablename__ = "sys_agent_profile_version"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("sys_tenant.id"))
    profile: Mapped[str] = mapped_column(String(24))
    version: Mapped[int]
    base_version: Mapped[int]
    restored_from: Mapped[int | None]
    focus: Mapped[str] = mapped_column(String(24))
    layout: Mapped[str] = mapped_column(String(24))
    example: Mapped[str] = mapped_column(String(24))
    author_id: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))
    reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("sys_user.id"))
    status: Mapped[str] = mapped_column(String(16))
    __table_args__ = (
        UniqueConstraint("tenant_id", "profile", "version"),
        CheckConstraint("status IN ('pending','published','rejected')"),
        CheckConstraint("version > base_version AND base_version > 0 AND author_id <> reviewer_id"),
        CheckConstraint("status <> 'published' OR reviewer_id IS NOT NULL"),
    )
