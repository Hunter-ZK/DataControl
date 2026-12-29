"""Department-bound feedback. Corrections never change governed facts directly."""
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.models import Base


class Correction(Base):
    __tablename__ = "biz_metadata_correction"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(36))
    department_id: Mapped[str] = mapped_column(String(36))
    author_id: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))
    kind: Mapped[str] = mapped_column(String(12))
    target_id: Mapped[str] = mapped_column(String(64))
    dataset_id: Mapped[str | None] = mapped_column(String(32))
    label: Mapped[str] = mapped_column(Text)
    attribute: Mapped[str] = mapped_column(String(64))
    description: Mapped[str] = mapped_column(Text)
    proposal: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12))
    revision: Mapped[int]
    events: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime]
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "department_id"], ["sys_department.tenant_id", "sys_department.id"]),
        CheckConstraint("status IN ('OPEN','ANSWERED','CLOSED') AND revision > 0"),
        Index("ix_correction_inbox", "tenant_id", "department_id", "status", "updated_at"),
        Index("ix_correction_author", "author_id", "updated_at"),
    )
