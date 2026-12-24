"""Scoped decisions store references only. Answers are always re-derived."""
from datetime import date, datetime

from sqlalchemy import ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.models import Base


class GuidanceRun(Base):
    __tablename__ = "sys_scoped_guidance"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("sys_tenant.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))
    request_key: Mapped[str] = mapped_column(String(36))
    fingerprint: Mapped[str] = mapped_column(String(64))
    intent: Mapped[str] = mapped_column(String(24))
    period: Mapped[date] = mapped_column()
    right_period: Mapped[date] = mapped_column()
    references_json: Mapped[str] = mapped_column(Text)
    selected: Mapped[str | None] = mapped_column(String(36))
    decision_key: Mapped[str | None] = mapped_column(String(36))
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column()
    expires_at: Mapped[datetime] = mapped_column()
    __table_args__ = (
        UniqueConstraint("user_id", "request_key", name="uq_guidance_request"),
        Index("ix_guidance_owner", "tenant_id", "user_id", "created_at"),
        Index("ix_guidance_expiry", "expires_at"),
    )
