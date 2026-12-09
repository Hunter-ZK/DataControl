import json
import sqlite3

import pytest

from scripts.knowledge_snapshot import export, verify


def test_snapshot_excludes_runtime_and_detects_changes(tmp_path):
    db = tmp_path / "metadata.db"
    with sqlite3.connect(db) as conn:
        conn.executescript("""
            CREATE TABLE sys_knowledge_epoch (id INTEGER, revision INTEGER);
            INSERT INTO sys_knowledge_epoch VALUES (1, 7);
            CREATE TABLE alembic_version (version_num TEXT);
            INSERT INTO alembic_version VALUES ('test');
            CREATE TABLE ast_dataset (id INTEGER, name TEXT);
            INSERT INTO ast_dataset VALUES (1, 'synthetic');
            CREATE TABLE ast_column (id INTEGER);
            CREATE TABLE biz_metric (id INTEGER);
            CREATE TABLE biz_business_rule (id INTEGER);
            CREATE TABLE sys_user (secret TEXT);
            INSERT INTO sys_user VALUES ('not-exported');
        """)
    a = tmp_path / "a.json"
    b = tmp_path / "b.json"
    first = export(db, a)
    assert first == export(db, b)
    assert b"not-exported" not in a.read_bytes()
    with pytest.raises(FileExistsError):
        export(db, a)
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE ast_dataset SET name='new'")
        conn.execute("UPDATE sys_knowledge_epoch SET revision=8")
    assert export(db, tmp_path / "c.json")["sha256"] != first["sha256"]
    doc = json.loads(a.read_bytes())
    doc["payload"]["knowledgeRevision"] = 8
    a.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(ValueError):
        verify(a)
