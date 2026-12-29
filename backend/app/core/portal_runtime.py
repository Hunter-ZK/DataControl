"""Opt-in staging profile for the scoped, model-free Portal and Admin surfaces."""
import os
import re
from urllib.parse import urlsplit

from sqlalchemy import text
from sqlalchemy.engine import make_url

from backend.app.core import access_policy
from backend.app.core.config import DATABASE_URL

SCHEMA = "20261229_0033"
HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,62}")


def origin(admin):
    key = "DATACONTROL_ADMIN_ORIGIN" if admin else "DATACONTROL_PORTAL_ORIGIN"
    value = os.getenv(key, "")
    try:
        host = urlsplit(value).hostname or ""
    except ValueError:
        host = ""
    if not HOST.fullmatch(host) or value != f"https://{host}" or len(host) > 253:
        raise RuntimeError(f"Staging requires a canonical https:// DNS origin in {key}")
    return value


def validate():
    if access_policy.ENV != "staging" or not access_policy.scoped_pilot():
        raise RuntimeError("Staging release gate requires scoped organization mode")
    if os.getenv("DATACONTROL_STAGING_PORTAL") != "1":
        raise RuntimeError("Staging release gate requires explicit Portal opt-in")
    if os.getenv("DATACONTROL_SCOPED_METRICS", "0") not in {"0", "1"}:
        raise RuntimeError("DATACONTROL_SCOPED_METRICS must be 0 or 1")
    if os.getenv("DATACONTROL_SCOPED_CORRECTIONS", "0") not in {"0", "1"}:
        raise RuntimeError("DATACONTROL_SCOPED_CORRECTIONS must be 0 or 1")
    if origin(False) == origin(True):
        raise RuntimeError("Staging requires separate Portal and Admin origins")
    url = make_url(DATABASE_URL)
    if url.drivername != "postgresql+psycopg" or not url.database or not url.username:
        raise RuntimeError("Staging requires an explicit PostgreSQL application database")
    if not url.host or {"host", "hostaddr", "service", "options", "dbname"} & set(url.query):
        raise RuntimeError("Staging requires an explicit database host without routing overrides")
    if url.host not in {"localhost", "127.0.0.1", "::1"} and url.query.get("sslmode") != "verify-full":
        raise RuntimeError("Remote staging database requires sslmode=verify-full")
    for key in ("DATACONTROL_ALLOW_EXTERNAL_TEST", "DATACONTROL_OFFICIAL_DEEPSEEK_DEV",
                "AGENT3_MCP_POC_MODE", "AGENT3_DEMO_MODE"):
        if os.getenv(key, "0") != "0":
            raise RuntimeError(f"Disable {key} for the scoped staging Portal")
    for key in (access_policy.PORTAL_KEY, access_policy.GATEWAY_KEY, "DEEPSEEK_API_KEY"):
        if os.getenv(key):
            raise RuntimeError("Do not provide Agent or model credentials to staging Portal")


def assert_ready(db):
    if db.get_bind().dialect.name != "postgresql":
        raise RuntimeError("Staging requires PostgreSQL")
    revision = db.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    if revision != SCHEMA:
        raise RuntimeError("Staging schema is not at the expected revision")
    if db.scalar(text("SHOW transaction_read_only")) != "off":
        raise RuntimeError("Staging needs the writable application primary")
    if not db.scalar(text("SELECT revision FROM sys_knowledge_epoch WHERE id = 1")):
        raise RuntimeError("Knowledge revision is unavailable")
    if db.scalar(text("SELECT 1 FROM sys_user WHERE username IN ('admin','demo','pilot_admin') "
                      "OR role NOT IN ('ADMIN','SCOPED') LIMIT 1")):
        raise RuntimeError("Staging refuses legacy users and demonstration credentials")
    if not db.scalar(text("SELECT 1 FROM sys_user WHERE role='ADMIN' AND status='ENABLED' LIMIT 1")):
        raise RuntimeError("Provision a dedicated bootstrap administrator first")


def allow_request(request, admin):
    # Only the trusted reverse proxy sets the ASGI scheme and the canonical host.
    expected = origin(admin)
    if (request.url.scheme != "https" or len(request.headers.getlist("host")) != 1
            or request.headers.get("host") != expected[8:]):
        return False
    if any(k in request.headers for k in ("authorization", "x-datacontrol-service", "x-datacontrol-run")):
        return False
    origins = request.headers.getlist("origin")
    return not origins or origins == [expected]
