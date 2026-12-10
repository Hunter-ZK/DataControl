"""Persistent organization and scoped role bindings.

A membership belongs to one tenant. Department permissions are granted through
independent role bindings, never by unioning permissions and scopes separately.
"""
from datetime import datetime

from sqlalchemy import DateTime, Boolean, ForeignKey, ForeignKeyConstraint, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.models import Base


class Tenant(Base):
    __tablename__ = "sys_tenant"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="ENABLED", nullable=False)


class Department(Base):
    __tablename__ = "sys_department"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("sys_tenant.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    __table_args__ = (UniqueConstraint("tenant_id", "id"), UniqueConstraint("tenant_id", "name"))


class Membership(Base):
    __tablename__ = "sys_membership"
    user_id: Mapped[int] = mapped_column(ForeignKey("sys_user.id"), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("sys_tenant.id"), nullable=False, index=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", nullable=False)
    __table_args__ = (UniqueConstraint("user_id", "tenant_id"),)


class ScopedRole(Base):
    __tablename__ = "sys_scoped_role"
    tenant_id: Mapped[str] = mapped_column(ForeignKey("sys_tenant.id"), primary_key=True)
    code: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)


class RolePermission(Base):
    __tablename__ = "sys_scoped_role_permission"
    tenant_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    role_code: Mapped[str] = mapped_column(String(64), primary_key=True)
    permission: Mapped[str] = mapped_column(String(64), primary_key=True)
    __table_args__ = (ForeignKeyConstraint(["tenant_id", "role_code"],
                                           ["sys_scoped_role.tenant_id", "sys_scoped_role.code"]),)


class RoleBinding(Base):
    __tablename__ = "sys_role_binding"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    role_code: Mapped[str] = mapped_column(String(64), nullable=False)
    department_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    __table_args__ = (
        ForeignKeyConstraint(["user_id", "tenant_id"], ["sys_membership.user_id", "sys_membership.tenant_id"]),
        ForeignKeyConstraint(["tenant_id", "role_code"], ["sys_scoped_role.tenant_id", "sys_scoped_role.code"]),
        ForeignKeyConstraint(["tenant_id", "department_id"], ["sys_department.tenant_id", "sys_department.id"]),
    )


class AssetScope(Base):
    __tablename__ = "sys_asset_scope"
    dataset_id: Mapped[str] = mapped_column(ForeignKey("ast_dataset.asset_id"), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    department_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    __table_args__ = (ForeignKeyConstraint(["tenant_id", "department_id"],
                                           ["sys_department.tenant_id", "sys_department.id"]),)

class OrganizationAudit(Base):
    __tablename__ = "sys_organization_audit"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("sys_tenant.id"), nullable=False, index=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("sys_user.id"), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    object_id: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class ScopedKnowledgeRule(Base):
    """Department-owned synthetic rule versions, separate from legacy global knowledge."""
    __tablename__ = "biz_scoped_knowledge_rule"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    department_id: Mapped[str] = mapped_column(String(36), nullable=False)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("ast_dataset.asset_id"), nullable=False)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="DRAFT")
    author_id: Mapped[int] = mapped_column(ForeignKey("sys_user.id"), nullable=False)
    reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("sys_user.id"))
    publisher_id: Mapped[int | None] = mapped_column(ForeignKey("sys_user.id"))
    review_note: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "department_id"], ["sys_department.tenant_id", "sys_department.id"]),
        UniqueConstraint("tenant_id", "department_id", "code", "version"),
    )
