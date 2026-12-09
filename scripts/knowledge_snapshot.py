"""Export and verify a transaction-consistent, metadata-only knowledge snapshot.

Snapshots are local sensitive release evidence, not application backups.
Never import business rows, account tables, or conversation history.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

TABLES = (
    "ast_catalog", "ast_dataset", "ast_column", "ast_tag", "ast_dataset_tag",
    "ast_change_log", "ast_common_sql", "ast_common_sql_dataset",
    "rel_table_lineage", "rel_column_lineage", "biz_stat_system", "biz_metric",
    "std_category", "std_code_table", "std_code_value", "std_data_standard",
    "std_word_root", "biz_business_rule", "biz_business_rule_asset",
)
MAX_BYTES = 64 * 1024 * 1024


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def capture(source: Path):
    if not source.is_file():
        raise FileNotFoundError("Application database not found")
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        revision = db.execute("SELECT revision FROM sys_knowledge_epoch WHERE id=1").fetchone()
        if revision is None:
            raise RuntimeError("Knowledge revision missing; upgrade schema first")
        present = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        tables = {}
        size = 0
        for name in TABLES:
            if name not in present:
                continue
            rows = []
            for row in db.execute(f"SELECT * FROM {name}"):
                item = dict(row)
                size += len(canonical(item))
                if size > MAX_BYTES:
                    raise RuntimeError("Snapshot exceeds local export budget")
                rows.append(item)
            tables[name] = sorted(rows, key=canonical)
        if not {"ast_dataset", "ast_column", "biz_metric", "biz_business_rule"} <= tables.keys():
            raise RuntimeError("Required knowledge tables missing")
        payload = {"schemaVersion": 1, "knowledgeRevision": revision[0],
                   "applicationSchema": db.execute("SELECT version_num FROM alembic_version").fetchone()[0],
                   "tables": tables}
        return {"payload": payload, "sha256": hashlib.sha256(canonical(payload)).hexdigest()}


def export(source: Path, output: Path):
    if source.resolve() == output.resolve():
        raise ValueError("Snapshot cannot replace application database")
    document = capture(source)
    data = canonical(document)
    if len(data) > MAX_BYTES:
        raise RuntimeError("Snapshot exceeds local export budget")
    output.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    return verify(output)


def verify(path: Path):
    if path.stat().st_size > MAX_BYTES:
        raise ValueError("Snapshot exceeds local verification budget")
    doc = json.loads(path.read_bytes())
    payload = doc["payload"]
    if (payload["schemaVersion"] != 1 or not isinstance(payload["knowledgeRevision"], int)
            or not set(payload["tables"]) <= set(TABLES)
            or not {"ast_dataset", "ast_column", "biz_metric", "biz_business_rule"} <= payload["tables"].keys()
            or hashlib.sha256(canonical(payload)).hexdigest() != doc["sha256"]):
        raise ValueError("Snapshot integrity or scope check failed")
    return {"verified": True, "revision": payload["knowledgeRevision"],
            "sha256": doc["sha256"], "counts": {k: len(v) for k, v in payload["tables"].items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--source", type=Path)
    group.add_argument("--verify", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.source and not args.output:
        parser.error("--source requires --output")
    print(json.dumps(verify(args.verify) if args.verify else export(args.source, args.output), indent=2))


if __name__ == "__main__":
    main()
