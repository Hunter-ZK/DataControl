"""Local SQLite application backup and isolated knowledge/index recovery drill.

No demo-data reset. No external service. A full application backup may contain
account hashes and conversation history; keep it inside the authorized network.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session

from backend.app.search.engine import SearchEngine
from backend.app.search.indexer import rebuild_search_index

TABLES = ("ast_dataset", "ast_column", "biz_metric", "std_code_table", "std_data_standard",
          "std_word_root", "biz_stat_system", "biz_business_rule", "biz_business_rule_asset",
          "ast_common_sql", "ast_common_sql_dataset")


def inspect_db(path: Path) -> dict:
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError("SQLite integrity check failed")
        present = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        missing = set(TABLES) - present
        if missing:
            raise RuntimeError("Missing knowledge tables; upgrade the application schema first: " + ", ".join(sorted(missing)))
        counts = {table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in TABLES}
        return {"counts": counts, "integrity": "ok"}


def backup(source: Path, destination: Path) -> dict:
    source, destination = source.resolve(), destination.resolve()
    if not source.is_file():
        raise FileNotFoundError("Source application SQLite database does not exist")
    if source == destination:
        raise ValueError("Backup destination must differ from the source")
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation, no clobber; restrict mode where supported.
    fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    try:
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src:
            with closing(sqlite3.connect(destination)) as dst:
                src.backup(dst)
        snapshot = inspect_db(destination)
    except Exception:
        destination.unlink(missing_ok=True)
        raise
    with destination.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return {**snapshot, "sha256": digest}


def quarantine_restored_runtime(path: Path) -> dict:
    """Apply only to an isolated restored application database before serving it."""
    from datetime import UTC, datetime
    stamp = datetime.now(UTC).replace(tzinfo=None).isoformat(sep=" ")
    counts = {}
    with closing(sqlite3.connect(path)) as db:
        present = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        required = {"sys_auth_session", "sys_agent_run_grant", "sys_agent_turn",
                    "sys_agent_conversation", "sys_agent_business_task"}
        if not required <= present:
            raise RuntimeError("Restore must be upgraded to current application schema")
        with db:
            for table in ("sys_auth_session", "sys_agent_run_grant"):
                counts[table] = db.execute(f"UPDATE {table} SET revoked_at=? WHERE revoked_at IS NULL",
                                           (stamp,)).rowcount
            counts["interruptedTurns"] = db.execute(
                "UPDATE sys_agent_turn SET status='interrupted', finished_at=?, error='Restore interrupted execution' "
                "WHERE status IN ('queued','running','cancel_requested')", (stamp,)).rowcount
            counts["clearedProviderSessions"] = db.execute(
                "UPDATE sys_agent_conversation SET session_id=NULL WHERE session_id IS NOT NULL").rowcount
            counts["recoveredTasks"] = db.execute(
                "UPDATE sys_agent_business_task SET status=CASE WHEN attempt<max_attempts THEN 'queued' ELSE 'failed' END, "
                "lease_until=NULL, version=version+1, updated_at=?, error='Restore invalidated worker lease' "
                "WHERE status='running'", (stamp,)).rowcount
    return counts


def recovery_drill(snapshot: Path) -> dict:
    before = inspect_db(snapshot)
    with tempfile.TemporaryDirectory(prefix="datacontrol-recovery-") as tmp:
        restored = Path(tmp) / "restored.db"
        index = Path(tmp) / "search.db"
        backup(snapshot, restored)
        quarantine = quarantine_restored_runtime(restored)
        engine = create_engine(URL.create("sqlite", database=str(restored)))
        try:
            with Session(engine) as db:
                index_count = rebuild_search_index(db, engine=SearchEngine(index))
        finally:
            engine.dispose()
        with closing(sqlite3.connect(index)) as db:
            actual_count = db.execute("SELECT COUNT(*) FROM asset_fts").fetchone()[0]
        after = inspect_db(restored)
        expected_count = sum(before["counts"][table] for table in TABLES[:7])
        if before != after or index_count != actual_count or actual_count != expected_count:
            raise RuntimeError("Restored knowledge counts or derivative index count differ")
        return {"passed": True, "restoredCounts": after["counts"], "rebuiltIndexCount": actual_count,
                "temporaryRestore": True, "sourceModified": False, "runtimeQuarantine": quarantine}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verify-rebuild", action="store_true")
    args = parser.parse_args()
    report = {"backup": backup(args.source, args.output)}
    if args.verify_rebuild:
        report["recovery"] = recovery_drill(args.output)
    print(json.dumps(report, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
