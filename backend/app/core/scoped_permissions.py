"""Scoped policy decisions. No fallback to legacy global roles for members."""
import json
import os

from sqlalchemy import and_, or_, select
from backend.app.core import access_policy

from backend.app.db.models import User
from backend.app.db.organization_models import (
    Department, Membership, RoleBinding, RolePermission, ScopedRole, Tenant,
)

# Fixed capability catalog; admin UI cannot invent permission codes.
BUILTINS = {
    "BASIC": ("基础用户", ("asset:read",)),
    "AGENT": ("Agent 使用者", ("agent:use",)),
    "SQL_TESTER": ("合成测试员", ("sql:test",)),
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
                            User.status == "ENABLED", User.role == "SCOPED")
                     .execution_options(populate_existing=True))


def _grant_rows(user_id):
    """Resolve complete grant pairs in SQL, including the current membership."""
    return (select(RoleBinding.department_id, RolePermission.permission)
            .select_from(RoleBinding)
            .join(Membership, and_(Membership.user_id == RoleBinding.user_id,
                                   Membership.tenant_id == RoleBinding.tenant_id))
            .join(User, User.id == Membership.user_id)
            .join(Tenant, Tenant.id == Membership.tenant_id)
            .join(ScopedRole, (ScopedRole.tenant_id == RoleBinding.tenant_id) &
                  (ScopedRole.code == RoleBinding.role_code))
            .join(RolePermission, (RolePermission.tenant_id == ScopedRole.tenant_id) &
                  (RolePermission.role_code == ScopedRole.code))
            .outerjoin(Department, and_(Department.tenant_id == RoleBinding.tenant_id,
                                        Department.id == RoleBinding.department_id))
            .where(RoleBinding.user_id == user_id, Tenant.status == "ENABLED",
                   User.status == "ENABLED", User.role == "SCOPED",
                   or_(ScopedRole.kind == "BUILTIN",
                       and_(ScopedRole.kind == "CUSTOM",
                            RolePermission.permission.in_(CUSTOM_PERMISSIONS))),
                   or_(and_(RoleBinding.department_id.is_(None),
                            RolePermission.permission.in_(UNIT_PERMISSIONS)),
                       and_(Department.id.is_not(None),
                            RolePermission.permission.in_(PERMISSIONS - UNIT_PERMISSIONS)))))


def grants(db, user_id):
    return [(dept, perm) for dept, perm in db.execute(_grant_rows(user_id))]


def readable_departments(user_id, tenant_id):
    """Embed in the asset statement so a revoked binding cannot survive in a Python set."""
    return (_grant_rows(user_id).with_only_columns(RoleBinding.department_id)
            .where(RoleBinding.tenant_id == tenant_id, Membership.must_change_password.is_(False),
                   RolePermission.permission == "asset:read"))


def allowed_in(db, user_id, tenant_id, permission, department_id=None):
    stmt = _grant_rows(user_id).where(RoleBinding.tenant_id == tenant_id,
                                      RoleBinding.department_id == department_id,
                                      RolePermission.permission == permission)
    return db.scalar(select(stmt.exists()))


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


def trial_departments(tenant, granted, feature):
    """Deployment cohorts only narrow the live grants. Staging requires explicit pairs."""
    if feature not in {"WORK", "GUIDANCE"} or not access_policy.scoped_pilot():
        return set()
    if access_policy.ENV not in {"development", "test", "staging"}:
        return set()
    if os.getenv(f"DATACONTROL_SCOPED_{feature}") != "1":
        return set()
    raw = os.getenv(f"DATACONTROL_{feature}_COHORT")
    if raw is None and access_policy.ENV in {"test", "development"}:
        return set(granted)
    try:
        config = json.loads(raw or "[]")
    except (ValueError, RecursionError):
        return set()
    if not isinstance(config, list) or not all(
        isinstance(pair, list) and len(pair) == 2 and all(
            isinstance(key, str) and 0 < len(key) <= 36 and key.strip() == key for key in pair)
        for pair in config
    ):
        return set()
    return set(granted).intersection(dept for unit, dept in config if unit == tenant)


def agent_sources(db, user_id, tenant_id, department_id):
    """Effective sources, keeping the binding, role and department on the same row."""
    stmt = _grant_rows(user_id).with_only_columns(RoleBinding.id, RoleBinding.role_code,
                                                   RolePermission.permission).where(
        Membership.must_change_password.is_(False), RoleBinding.tenant_id == tenant_id,
        RoleBinding.department_id == department_id,
        RolePermission.permission.in_(("asset:read", "agent:use")),
    ).order_by(RoleBinding.id, RolePermission.permission)
    return [{"bindingId": key, "role": role, "permission": permission}
            for key, role, permission in db.execute(stmt)]


def inventory_departments(db, user_id):
    if not access_policy.scoped_pilot():
        return set()
    entries = set(grants(db, user_id))
    return {department for department, permission in entries
            if department and permission == "asset:maintain" and (department, "asset:read") in entries}


def correction_departments(db, user_id):
    return inventory_departments(db, user_id) if access_policy.corrections_enabled() else set()
