"""Server-side, default-deny permission decisions via Casbin.

Keep existing ADMIN/DEVELOPER grants unchanged until the business role matrix
is approved. Resource ownership checks remain separate and mandatory.
"""
from functools import lru_cache

import casbin

_MODEL = """
[request_definition]
r = sub, obj
[policy_definition]
p = sub, obj
[policy_effect]
e = some(where (p.eft == allow))
[matchers]
m = r.sub == p.sub && r.obj == p.obj
"""

_ADMIN_PERMISSIONS = (
    "admin:access", "rule:create", "rule:read", "rule:update",
    "rule:submit", "rule:review", "rule:publish",
)


@lru_cache(maxsize=1)
def _enforcer():
    model = casbin.Model()
    model.load_model_from_text(_MODEL)
    enforcer = casbin.Enforcer(model)
    for role in ("ADMIN", "DEVELOPER"):
        for permission in _ADMIN_PERMISSIONS:
            enforcer.add_policy(role, permission)
    return enforcer


def allowed(role: str | None, permission: str) -> bool:
    return bool(_enforcer().enforce(str(role or "").upper(), permission))
