"""Append-only, department-owned table definitions at recorded change points."""
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKeyConstraint, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.models import Base


class InventoryPoint(Base):
    __tablename__ = "biz_inventory_point"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(36))
    department_id: Mapped[str] = mapped_column(String(36))
    dataset_id: Mapped[str] = mapped_column(String(32))
    revision: Mapped[int]
    stamp: Mapped[datetime] = mapped_column(DateTime)
    kind: Mapped[str] = mapped_column(String(16))
    catalog_code: Mapped[str] = mapped_column(String(64))
    catalog_name: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16))
    table_name: Mapped[str] = mapped_column(String(180))
    biz_name: Mapped[str] = mapped_column(String(128))
    field_count: Mapped[int]
    image: Mapped[str] = mapped_column(Text)
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "department_id"], ["sys_department.tenant_id", "sys_department.id"]),
        UniqueConstraint("tenant_id", "department_id", "dataset_id", "revision"),
        CheckConstraint("revision > 0 AND field_count >= 0"),
        CheckConstraint("kind IN ('baseline','register','assign','change','reverse','move','approve','revoke','gap')"),
        Index("ix_inventory_point_day", "tenant_id", "department_id", "stamp", "dataset_id"),
    )
