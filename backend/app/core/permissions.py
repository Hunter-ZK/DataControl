"""Legacy grants only. Organization identities must use scoped_permissions."""

_ADMIN_PERMISSIONS = frozenset({
    "admin:access", "rule:create", "rule:read", "rule:update",
    "rule:submit", "rule:review", "rule:publish",
})


def allowed(role: str | None, permission: str) -> bool:
    return (role or "").upper() in {"ADMIN", "DEVELOPER"} and permission in _ADMIN_PERMISSIONS
