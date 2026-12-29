"""S1 local access policy. Production remains blocked until S6 gates exist."""
from __future__ import annotations

import hmac
import json
import os
from pathlib import Path

ENV = os.getenv("DATACONTROL_ENV", "development").strip().lower()
ROOT = Path(__file__).resolve().parents[3]
SERVICE_FILE = ROOT / ".local" / "security" / "services.json"
PORTAL_KEY = "DATACONTROL_PORTAL_SERVICE_TOKEN"
GATEWAY_KEY = "DATACONTROL_GATEWAY_SERVICE_TOKEN"

# Only these metadata GET endpoints may be called by the internal read service.
# A service credential is never a user, administrator or task owner.
METADATA_ROOTS = frozenset({
    "tables", "columns", "catalogs", "code-tables", "data-standards",
    "word-roots", "metrics", "stat-systems", "search", "semantic",
    "relations", "agent-assets", "sql-examples",
})


def scoped_pilot():
    return os.getenv("DATACONTROL_SCOPED_PILOT") == "1"


def metrics_enabled():
    default = "1" if ENV in {"development", "test"} else "0"
    return scoped_pilot() and os.getenv("DATACONTROL_SCOPED_METRICS", default) == "1"


def check_startup():
    if ENV == "staging":
        from backend.app.core.portal_runtime import validate
        validate()
        return
    if ENV not in {"development", "test"}:
        raise RuntimeError("S0 release gate: production startup blocked pending system security acceptance")


def service_token(key):
    value = os.getenv(key)
    if value is None and ENV == "development" and SERVICE_FILE.is_file():
        # Local-only compatibility for independently launched trusted Worker.
        # Not a production secret manager or a sandbox.
        data = json.loads(SERVICE_FILE.read_text(encoding="utf-8"))
        value = data.get(key)
    return value if isinstance(value, str) and len(value) >= 32 else None


def service_headers(key):
    value = service_token(key)
    return {"X-DataControl-Service": value} if value else {}


def is_metadata_service(method, path, token):
    parts = path.split("/")
    if (method != "GET" or len(parts) < 4 or parts[:3] != ["", "api", "v1"]
            or parts[3] not in METADATA_ROOTS):
        return False
    expected = service_token(PORTAL_KEY)
    return bool(expected and token and hmac.compare_digest(expected.encode(), token.encode()))


def external_models_allowed():
    return ENV == "test" or (ENV == "development" and os.getenv("DATACONTROL_ALLOW_EXTERNAL_TEST") == "1")


def is_grant_verifier(method, path, token):
    if method != "POST" or path not in {"/api/v1/internal/run-grants/check",
                                        "/api/v1/internal/run-grants/activate",
                                        "/api/v1/internal/run-grants/heartbeat"}:
        return False
    expected = service_token(PORTAL_KEY)
    return bool(expected and token and hmac.compare_digest(expected.encode(), token.encode()))


def official_deepseek_dev():
    return ENV == "development" and os.getenv("DATACONTROL_OFFICIAL_DEEPSEEK_DEV") == "1"


def model_allowed(mode):
    if scoped_pilot():
        return False
    if official_deepseek_dev():
        return mode == "deepseek"
    return mode == "local-deepseek" or (mode in {"deepseek", "free-test"} and external_models_allowed())


def business_model_mode():
    return "deepseek" if official_deepseek_dev() else "local-deepseek"


def corrections_enabled():
    return scoped_pilot() and os.getenv("DATACONTROL_SCOPED_CORRECTIONS", "0") == "1"
