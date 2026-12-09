from backend.app.core.permissions import allowed
from backend.app.core.security import (
    _legacy_hash, hash_password, password_needs_upgrade, verify_password,
)


def test_new_passwords_are_argon2id_and_legacy_can_migrate():
    password = "synthetic-long-password-123"
    legacy = _legacy_hash(password)
    assert verify_password(password, legacy)
    assert password_needs_upgrade(legacy)
    encoded = hash_password(password)
    assert encoded.startswith("$argon2id$")
    assert verify_password(password, encoded)
    assert not verify_password("wrong", encoded)
    assert not password_needs_upgrade(encoded)
    assert not verify_password(password, "$argon2id$invalid")


def test_permissions_default_deny_and_preserve_existing_admin_roles():
    for role in ("ADMIN", "DEVELOPER"):
        assert allowed(role, "admin:access")
        assert allowed(role, "rule:review")
        assert not allowed(role, "unknown:permission")
    for role in ("USER", "UNKNOWN", None):
        assert not allowed(role, "admin:access")
        assert not allowed(role, "rule:publish")
