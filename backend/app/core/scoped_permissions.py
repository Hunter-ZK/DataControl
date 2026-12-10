"""Scoped policy decisions. No fallback to legacy global roles for members."""
from sqlalchemy import select

from backend.app.db.models import User
from backend.app.db.organization_models import (
    Department, Membership, RoleBinding, RolePermission, ScopedRole, Tenant,
)

# Fixed capability catalog; admin UI cannot invent permission codes.
BUILTINS = {
    "BASIC": ("基础用户", ("asset:read",)),
    "AGENT": ("Agent 使用者", ("agent:use", "sql:test")),
    "MAINTAINER": ("数据维护员", ("asset:read", "asset:maintain")),
    "AUTHOR": ("知识编制员", ("knowledge:author",)),
    "REVIEWER": ("知识审核员", ("knowledge:review",)),
    "PUBLISHER": ("知识发布员", ("knowledge:publish",)),
    "AUDITOR": ("安全审计员", ("audit:read",)),
    "UNIT_ADMIN": ("单位管理员", ("org:manage", "user:manage", "role:manage")),
}
# Custom roles cannot grant organization administration or audit privileges.
CUSTOM_PERMISSIONS = frozenset(p for code, (_, perms) in BUILTINS.items()
                               if code not in {"UNIT_ADMIN", "AUDITOR"} for p in perms)
PERMISSIONS = frozenset(p for _, perms in BUILTINS.values() for p in perms)
ADMIN_PERMISSIONS = frozenset({"org:manage", "user:manage", "role:manage", "audit:read",
                               "asset:maintain", "knowledge:author", "knowledge:review", "knowledge:publish"})
UNIT_PERMISSIONS = frozenset({"org:manage", "user:manage", "role:manage"})


def initialize_roles(db, tenant_id):
    for code, (name, permissions) in BUILTINS.items():
        db.add(ScopedRole(tenant_id=tenant_id, code=code, name=name, kind="BUILTIN"))
        db.flush()
        db.add_all(RolePermission(tenant_id=tenant_id, role_code=code, permission=p)
                   for p in permissions)


def active_membership(db, user_id):
    return db.scalar(select(Membership).join(Tenant, Tenant.id == Membership.tenant_id)
                     .join(User, User.id == Membership.user_id)
                     .where(Membership.user_id == user_id, Tenant.status == "ENABLED",
                            User.status == "ENABLED", User.role == "SCOPED"))


def grants(db, user_id):
    membership = active_membership(db, user_id)
    if membership is None:
        return []
    stmt = (select(RoleBinding.department_id, RolePermission.permission)
            .select_from(RoleBinding)
            .join(ScopedRole, (ScopedRole.tenant_id == RoleBinding.tenant_id) &
                  (ScopedRole.code == RoleBinding.role_code))
            .join(RolePermission, (RolePermission.tenant_id == ScopedRole.tenant_id) &
                  (RolePermission.role_code == ScopedRole.code))
            .where(RoleBinding.user_id == user_id, RoleBinding.tenant_id == membership.tenant_id))
    valid_departments = set(db.scalars(select(Department.id).where(
        Department.tenant_id == membership.tenant_id)))
    return [(dept, perm) for dept, perm in db.execute(stmt)
            if perm in PERMISSIONS and ((dept is None and perm in UNIT_PERMISSIONS) or
                                        (dept in valid_departments and perm not in UNIT_PERMISSIONS))]


def allowed_in(db, user_id, tenant_id, permission, department_id=None):
    membership = active_membership(db, user_id)
    if not membership or membership.tenant_id != tenant_id:
        return False
    return (department_id, permission) in grants(db, user_id)


def departments_for(db, user_id, permission):
    return {dept for dept, perm in grants(db, user_id) if dept is not None and perm == permission}


def admin_access(db, user_id):
    return any(perm in ADMIN_PERMISSIONS for _, perm in grants(db, user_id))


KNOWLEDGE_PERMISSIONS = frozenset({"knowledge:author", "knowledge:review", "knowledge:publish"})


def knowledge_departments(db, user_id):
    """Knowledge operations require read and action grants in the SAME department."""
    entries = set(grants(db, user_id))
    return {dept for dept, permission in entries
            if dept is not None and permission in KNOWLEDGE_PERMISSIONS
            and (dept, "asset:read") in entries}
