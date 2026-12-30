from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _columns(connection: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}


def test_upgrade_from_pre_alembic_p0_schema(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy_p0.db"
    connection = sqlite3.connect(db_path)
    connection.executescript(
        """
        CREATE TABLE ast_dataset (
            asset_id VARCHAR(32) NOT NULL PRIMARY KEY,
            table_name VARCHAR(128) NOT NULL,
            workspace_code VARCHAR(64) NOT NULL
        );
        CREATE UNIQUE INDEX ix_ast_dataset_table_name ON ast_dataset(table_name);
        CREATE TABLE alembic_version (
            version_num VARCHAR(32) NOT NULL PRIMARY KEY
        );
        INSERT INTO alembic_version(version_num) VALUES ('20260920_0001');

        CREATE TABLE std_code_table (
            asset_id VARCHAR(32) NOT NULL PRIMARY KEY,
            code_table_no VARCHAR(64) NOT NULL UNIQUE,
            code_table_name VARCHAR(128) NOT NULL,
            description TEXT,
            status VARCHAR(16) NOT NULL
        );
        INSERT INTO std_code_table(asset_id, code_table_no, code_table_name, description, status)
        VALUES ('CT000001', 'CD_STATUS', '业务状态', 'legacy row', 'EFFECTIVE');

        CREATE TABLE biz_metric (
            asset_id VARCHAR(32) NOT NULL PRIMARY KEY,
            metric_code VARCHAR(64) NOT NULL UNIQUE,
            metric_name VARCHAR(128) NOT NULL,
            aliases VARCHAR(500),
            biz_definition TEXT,
            source_dataset_id VARCHAR(32) NOT NULL,
            aggregation VARCHAR(16) NOT NULL,
            measure_column VARCHAR(128) NOT NULL,
            time_field VARCHAR(128) NOT NULL,
            caliber_desc TEXT,
            status VARCHAR(16) NOT NULL
        );
        INSERT INTO biz_metric(
            asset_id, metric_code, metric_name, source_dataset_id,
            aggregation, measure_column, time_field, status
        ) VALUES (
            'MT000001', 'metric_001', '各项贷款余额', 'DS000001',
            'sum', 'balance_amt', 'dt', 'ONLINE'
        );
        """
    )
    connection.commit()
    connection.close()

    env = os.environ.copy()
    env["DATACONTROL_DATABASE_URL"] = f"sqlite:///{db_path}"
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=ROOT,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )

    connection = sqlite3.connect(db_path)
    try:
        code_columns = _columns(connection, "std_code_table")
        metric_columns = _columns(connection, "biz_metric")
        lineage_columns = _columns(connection, "rel_column_lineage")
        assert {"en_name", "category_code", "source_standard", "version", "owner"} <= code_columns
        assert {
            "stat_system_code",
            "time_additivity",
            "valid_dimensions",
            "metric_kind",
            "numerator_metric_code",
            "denominator_metric_code",
            "formula",
            "time_grain",
            "latest_strategy",
            "mandatory_filters",
            "semantic_notes",
        } <= metric_columns
        assert {
            "src_dataset_id",
            "src_column_id",
            "dst_dataset_id",
            "dst_column_id",
            "transformation",
            "task_name",
            "evidence",
            "relation_type",
        } <= lineage_columns

        code_row = connection.execute(
            "SELECT code_table_name, description FROM std_code_table WHERE asset_id='CT000001'"
        ).fetchone()
        metric_row = connection.execute(
            "SELECT metric_name, time_additivity, metric_kind, latest_strategy "
            "FROM biz_metric WHERE asset_id='MT000001'"
        ).fetchone()
        assert code_row == ("业务状态", "legacy row")
        assert metric_row == ("各项贷款余额", "ADDITIVE", "BASE", "MAX")

        revision = connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        assert revision == "20261230_0036"
        assert {"visited_on", "metric_id", "user_id"} <= _columns(connection, "evt_metric_visit")
        if _columns(connection, "ast_column"):
            assert "is_primary_key" in _columns(connection, "ast_column")
        assert {"tenant_id", "department_id", "dataset_id", "author_id", "reviewer_id", "publisher_id", "revision"} <= _columns(connection, "biz_scoped_knowledge_rule")
        assert "must_change_password" in _columns(connection, "sys_membership")
        assert {"tenant_id", "actor_id", "action", "object_id"} <= _columns(connection, "sys_organization_audit")
        assert {"tenant_id", "department_id", "role_code", "user_id"} <= _columns(connection, "sys_role_binding")
        assert {"dataset_id", "tenant_id", "department_id"} <= _columns(connection, "sys_asset_scope")
        assert {"rule_id", "asset_type", "asset_id"} <= _columns(connection, "biz_business_rule_asset")
        assert {"row_revision", "review_status", "version", "reviewed_at", "review_digest", "metric_codes_json"} <= _columns(connection, "ast_common_sql")
        assert {"id", "rule_code", "version", "row_revision", "rule_name", "rule_type", "content", "status", "created_by", "submitted_by", "reviewed_by", "review_note", "published_by", "published_at"} <= _columns(connection, "biz_business_rule")
        assert {"id", "user_id", "title", "result_json"} <= _columns(connection, "sys_naming_run")
        assert "task_tier" in _columns(connection, "sys_agent_conversation")
        assert {"id", "user_id", "model_mode", "session_id"} <= _columns(connection, "sys_agent_conversation")
        assert {"id", "conversation_id", "display_question", "status"} <= _columns(connection, "sys_agent_turn")
        assert {"turn_id", "call_id", "tool", "status"} <= _columns(connection, "sys_agent_tool_event")
        assert {"turn_id", "sequence", "event_type", "payload_json"} <= _columns(connection, "sys_agent_debug_event")
        assert {"request_key", "status", "version", "lease_until", "attempt"} <= _columns(connection, "sys_agent_business_task")
        assert {"token_sha256", "user_id", "expires_at", "revoked_at"} <= _columns(connection, "sys_auth_session")
        assert {"knowledge_revision", "activated_at", "execution_lease_until", "auth_session_digest", "token_sha256", "run_id", "user_id", "expires_at", "revoked_at"} <= _columns(connection, "sys_agent_run_grant")
        assert {"id", "revision"} <= _columns(connection, "sys_knowledge_epoch")
        assert {"key", "window", "attempts"} <= _columns(connection, "sys_login_throttle")
        epoch = connection.execute("SELECT revision FROM sys_knowledge_epoch WHERE id=1").fetchone()[0]
        connection.execute("UPDATE biz_metric SET metric_name=metric_name WHERE asset_id='MT000001'")
        assert connection.execute("SELECT revision FROM sys_knowledge_epoch WHERE id=1").fetchone()[0] == epoch + 1
        connection.rollback()
        assert connection.execute("SELECT revision FROM sys_knowledge_epoch WHERE id=1").fetchone()[0] == epoch
        assert {"task_type", "plan_revision"} <= _columns(connection, "sys_agent_business_task")
        assert {"task_id", "plan_revision", "stage", "content_sha256"} <= _columns(connection, "sys_agent_task_checkpoint")
        assert {"task_id", "attempt", "content_sha256"} <= _columns(connection, "sys_agent_task_artifact")
        assert {"task_id", "task_version", "actor_id"} <= _columns(connection, "sys_agent_task_decision")
        indices = {row[1] for row in connection.execute("PRAGMA index_list(sys_agent_turn)")}
        assert "uq_agent_one_open_turn" in indices
    finally:
        connection.close()


def test_upgrade_from_existing_0008_creates_business_rule_lifecycle_table(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy_0008.db"
    connection = sqlite3.connect(db_path)
    connection.executescript(
        """
        CREATE TABLE ast_dataset (
            asset_id VARCHAR(32) NOT NULL PRIMARY KEY,
            table_name VARCHAR(128) NOT NULL,
            workspace_code VARCHAR(64) NOT NULL
        );
        CREATE UNIQUE INDEX ix_ast_dataset_table_name ON ast_dataset(table_name);
        CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY);
        INSERT INTO alembic_version(version_num) VALUES ('20261029_0008');
        """
    )
    connection.commit()
    connection.close()

    env = os.environ.copy()
    env["DATACONTROL_DATABASE_URL"] = f"sqlite:///{db_path}"
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=ROOT,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )

    connection = sqlite3.connect(db_path)
    try:
        columns = _columns(connection, "biz_business_rule")
        assert {
            "id", "rule_code", "version", "rule_name", "rule_type", "content",
            "status", "created_by", "submitted_by", "reviewed_by", "review_note",
            "published_by", "published_at",
        } <= columns
        assert connection.execute(
            "SELECT version_num FROM alembic_version"
        ).fetchone()[0] == "20261230_0036"
        assert {"rule_id", "asset_type", "asset_id"} <= _columns(connection, "biz_business_rule_asset")
    finally:
        connection.close()


def test_fresh_upgrade_matches_alembic_metadata(tmp_path: Path) -> None:
    # Separate interpreters are essential. Loading the API or previous migrations
    # in the same process could mask incomplete metadata in env.py.
    env = {**os.environ, "DATACONTROL_DATABASE_URL": f"sqlite:///{tmp_path / 'metadata.db'}"}
    for args in (("upgrade", "head"), ("check",)):
        subprocess.run([sys.executable, "-m", "alembic", *args], cwd=ROOT, check=True, env=env)


def test_correction_upgrade_checks_bootstrapped_schema_before_stamping(tmp_path: Path) -> None:
    path = tmp_path / "correction.db"
    env = dict(os.environ, DATACONTROL_DATABASE_URL=f"sqlite:///{path}")
    command = [sys.executable, "-m", "alembic", "upgrade", "head"]
    subprocess.run(command, cwd=ROOT, env=env, capture_output=True, check=True)
    db = sqlite3.connect(path)
    try:
        # A complete schema left by a bootstrap is accepted.
        with db:
            db.execute("UPDATE alembic_version SET version_num='20261227_0032'")
        subprocess.run(command, cwd=ROOT, env=env, capture_output=True, check=True)
        assert db.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "20261230_0036"
        with db:
            db.execute("UPDATE alembic_version SET version_num='20261227_0032'")
            db.execute("DROP INDEX ix_correction_inbox")
        refused = subprocess.run(command, cwd=ROOT, env=env, capture_output=True)
        assert refused.returncode and b"Incompatible biz_metadata_correction" in refused.stderr
        assert db.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "20261227_0032"
    finally:
        db.close()
