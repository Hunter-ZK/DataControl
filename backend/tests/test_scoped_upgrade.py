"""Upgrade an existing 0023-shaped catalog without inferring ownership by name."""
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def test_legacy_namespace_and_privilege_split(tmp_path):
    path = tmp_path / "upgrade.db"
    env = dict(os.environ, DATACONTROL_ENV="test", DATACONTROL_DATABASE_URL="sqlite:///" + path.as_posix())

    def upgrade(target):
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", target],
                       cwd=ROOT, env=env, check=True)

    upgrade("20261210_0023")
    with closing(sqlite3.connect(path)) as conn, conn:
        # 0001 creates current ORM metadata on empty databases. Restore the
        # historical unique index and absence of owner_tenant_id explicitly.
        conn.executescript("""
            DROP INDEX uq_dataset_owner_name;
            DROP INDEX uq_dataset_unassigned_name;
            DROP INDEX ix_ast_dataset_table_name;
            ALTER TABLE ast_dataset DROP COLUMN owner_tenant_id;
            CREATE UNIQUE INDEX ix_ast_dataset_table_name ON ast_dataset (table_name);
            INSERT INTO sys_tenant VALUES ('a','A','ENABLED'),('b','B','ENABLED');
            INSERT INTO sys_department VALUES ('d','a','dept');
            INSERT INTO sys_scoped_role VALUES ('a','AGENT','Agent','BUILTIN');
            INSERT INTO sys_scoped_role_permission VALUES ('a','AGENT','agent:use'),('a','AGENT','sql:test');
            INSERT INTO ast_catalog(catalog_code,catalog_name) VALUES ('c','test');
            INSERT INTO ast_dataset(asset_id,table_name,biz_name,workspace_code,layer_code,catalog_code,
                                    status,is_common,updated_at)
              VALUES ('stable','same','name','w','ODS','c','ONLINE',0,CURRENT_TIMESTAMP),
                     ('pending','other','other','w','ODS','c','ONLINE',0,CURRENT_TIMESTAMP);
            INSERT INTO sys_asset_scope VALUES ('stable','a','d');
        """)
    upgrade("head")
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute("SELECT asset_id,owner_tenant_id FROM ast_dataset ORDER BY asset_id").fetchall() == [
            ("pending", None), ("stable", "a")]
        assert conn.execute("SELECT role_code,permission FROM sys_scoped_role_permission "
                            "WHERE tenant_id='a' ORDER BY role_code").fetchall() == [
            ("AGENT", "agent:use"), ("SQL_TESTER", "sql:test")]
        assert conn.execute("SELECT count(*) FROM sys_role_binding").fetchone()[0] == 0
        insert = """INSERT INTO ast_dataset(asset_id,table_name,biz_name,workspace_code,layer_code,catalog_code,
                    status,is_common,updated_at,owner_tenant_id)
                    VALUES (?,'same','name','w','ODS','c','ONLINE',0,CURRENT_TIMESTAMP,?)"""
        conn.execute(insert, ("allowed", "b"))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(insert, ("duplicate", "a"))


def test_incomplete_catalog_cannot_claim_current_schema(tmp_path):
    path = tmp_path / "broken.db"
    env = dict(os.environ, DATACONTROL_ENV="test", DATACONTROL_DATABASE_URL="sqlite:///" + path.as_posix())
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.executescript("""
            CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY);
            INSERT INTO alembic_version VALUES ('20261210_0023');
        """)
    result = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                            cwd=ROOT, env=env, capture_output=True)
    assert result.returncode and b"Missing asset catalog" in result.stderr
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "20261210_0023"
