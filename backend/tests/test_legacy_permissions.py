from backend.app.core.permissions import allowed


def test_explicit_legacy_grants_only():
    for role in ("ADMIN", "developer"):
        for action in ("admin:access", "rule:create", "rule:read", "rule:update",
                       "rule:submit", "rule:review", "rule:publish"):
            assert allowed(role, action)
        assert not allowed(role, "asset:read")
        assert not allowed(role, "rule:*")
    for role in ("SCOPED", None, "UNIT_ADMIN", "USER", "ADMIN "):
        assert not allowed(role, "admin:access")
        assert not allowed(role, "rule:publish")
