"""Append-only metadata contract versions. Only lifecycle decisions mutate a version."""
from datetime import date, datetime

from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.models import Base


class MetadataContract(Base):
    __tablename__ = "sys_metadata_contract"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(36))
    department_id: Mapped[str] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(12))
    dataset_id: Mapped[str] = mapped_column(ForeignKey("ast_dataset.asset_id"))
    # Empty string for a dataset declaration. A target is also checked against
    # current AssetScope on every read, proposal, decision and delivery.
    target_id: Mapped[str] = mapped_column(String(32))
    version: Mapped[int]
    valid_from: Mapped[date]
    valid_to: Mapped[date | None]
    payload: Mapped[str] = mapped_column(Text)
    fingerprint: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16))
    author_id: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))
    reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("sys_user.id"))
    withdrawn_by: Mapped[int | None] = mapped_column(ForeignKey("sys_user.id"))
    created_at: Mapped[datetime]
    decided_at: Mapped[datetime | None]
    withdrawn_at: Mapped[datetime | None]
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "department_id"], ["sys_department.tenant_id", "sys_department.id"]),
        UniqueConstraint("tenant_id", "department_id", "kind", "dataset_id", "target_id", "version"),
        CheckConstraint("status IN ('pending','approved','rejected','revoked','superseded')"),
        CheckConstraint("kind IN ('dataset','join','template')"),
        CheckConstraint("(kind = 'dataset' AND target_id = '') OR "
                        "(kind <> 'dataset' AND target_id <> '' AND target_id <> dataset_id)"),
        CheckConstraint("valid_to IS NULL OR valid_to > valid_from"),
        CheckConstraint("version > 0 AND reviewer_id <> author_id"),
        CheckConstraint("status = 'pending' OR (reviewer_id IS NOT NULL AND decided_at IS NOT NULL)"),
        Index("ix_metadata_contract_live", "tenant_id", "department_id", "dataset_id", "status"),
    )
