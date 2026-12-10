"""Explicit deny-by-default boundary for the staged organization pilot.

Legacy APIs, unscoped service credentials, search index and Agent are not
certified for shared tenants. Never let a managed account fall through.
"""
from sqlalchemy import select
from backend.app.core import access_policy
from backend.app.db.organization_models import Membership, Tenant


def has_organizations(db):
    return db.scalar(select(Tenant.id).limit(1)) is not None


def deny_reason(db, user, path):
    auth = path in {
        "/api/v1/auth/me", "/api/v1/auth/logout", "/api/v1/auth/logout-all",
        "/api/v1/auth/password", "/api/v1/admin/auth/me", "/api/v1/admin/auth/logout",
        "/api/v1/admin/auth/password",
    }
    if user is not None and user.role == "SCOPED":
        member = db.get(Membership, user.id)
        if member is None:
            return "Organization membership required"
        if auth:
            return None
        if member.must_change_password:
            return "Password change required"
        if not access_policy.scoped_pilot():
            return "Scoped pilot is not enabled"
        if not (path.startswith("/api/v1/admin/organization/") or
                path.startswith("/api/v1/scoped/")):
            return "Legacy endpoint not authorized for organization accounts"
    if not access_policy.scoped_pilot() and not auth and has_organizations(db):
        return "Organization database requires scoped pilot mode"
    if access_policy.scoped_pilot() and not auth:
        if path.startswith("/api/v1/admin/organization/") or path.startswith("/api/v1/scoped/"):
            return None
        return "Endpoint not accepted for scoped pilot"
    return None
