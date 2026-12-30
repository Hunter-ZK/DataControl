"""Run migrations and scoped regressions inside a new, private test schema.

Set DATACONTROL_TEST_POSTGRES_URL to an isolated localhost database whose name
starts with dc_test_. No business connection or source/target migration.
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]


def main():
    if os.getenv("DATACONTROL_ENV") != "test":
        raise SystemExit("PostgreSQL verification requires DATACONTROL_ENV=test")
    # libpq can route a loopback hostname to a different address via these settings.
    if os.getenv("PGHOSTADDR") or os.getenv("PGSERVICE"):
        raise SystemExit("Unset PGHOSTADDR and PGSERVICE before PostgreSQL verification")
    url = make_url(os.environ["DATACONTROL_TEST_POSTGRES_URL"])
    if (url.drivername != "postgresql+psycopg" or url.host not in {"localhost", "127.0.0.1", "::1"}
            or not (url.database or "").startswith("dc_test_") or url.query):
        raise SystemExit("Use an isolated loopback postgresql+psycopg test URL without query parameters")
    schema = "dc_case_" + uuid4().hex
    engine = create_engine(url)
    target = url.update_query_dict({"options": "-csearch_path=" + schema}).render_as_string(hide_password=False)
    env = {**os.environ, "DATACONTROL_DATABASE_URL": target, "DATACONTROL_TEST_POSTGRES_URL": target}
    with engine.begin() as conn:
        conn.execute(text(f"CREATE SCHEMA {schema}"))
    try:
        with create_engine(target).connect() as conn:
            if conn.scalar(text("select current_schema()")) != schema:
                raise RuntimeError("Test schema mismatch")
        for args in [
            ["alembic", "upgrade", "20261210_0023"],
            ["alembic", "upgrade", "head"],
            ["pytest", "-q", "--tb=short", "backend/tests/test_scoped_field_lookup.py",
             "backend/tests/test_scoped_metrics.py", "backend/tests/test_scoped_references.py",
             "backend/tests/test_reference_registry.py", "backend/tests/test_metric_cases.py",
             "backend/tests/test_inventory_history.py",
             "backend/tests/test_report_governance.py", "backend/tests/test_native_dictionary_changes.py",
             "backend/tests/test_scoped_reports.py", "backend/tests/test_report_ranking.py", "backend/tests/test_scoped_guidance.py",
             "backend/tests/test_scoped_work.py", "backend/tests/test_agent_admission.py",
             "backend/tests/test_native_operations.py", "backend/tests/test_metadata_corrections.py",
             "backend/tests/test_native_dictionary.py", "backend/tests/test_postgres_foundation.py"],
        ]:
            subprocess.run([sys.executable, "-m", *args], env=env, cwd=ROOT, check=True)
    finally:
        with engine.begin() as conn:
            conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        engine.dispose()


if __name__ == "__main__":
    main()
