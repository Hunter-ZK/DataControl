"""Initialize the synthetic corpus only on an EMPTY local SQLite application DB.

A normal setup can call this on an existing DB; it will leave it untouched.
Never reset a populated database, even if an operator believes it is synthetic.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import inspect, text
from backend.app.db.session import engine

SCRIPTS = (
    "generate_demo_data.py", "enrich_p1_data.py", "enrich_p3_reference.py",
    "enrich_p2_realistic_corpus.py", "enrich_next_p1_lineage.py",
    "enrich_next_p2_semantics.py", "rebuild_search_index.py",
    "generate_p2_question_bank.py", "generate_p3_question_bank.py",
    "validate_p2_corpus_quality.py",
)


def require_local_seed_environment():
    if os.getenv("DATACONTROL_ENV", "development").strip().lower() not in {"development", "test"}:
        raise RuntimeError("Synthetic initialization is forbidden outside development/test")
    if engine.dialect.name != "sqlite":
        raise RuntimeError("Synthetic initialization requires a dedicated SQLite application database")


def database_is_empty():
    # Table names are obtained from SQLAlchemy inspection, not user input.
    with engine.connect() as connection:
        for name in inspect(connection).get_table_names():
            if name in {"alembic_version", "sys_knowledge_epoch"}:
                continue
            quoted = connection.dialect.identifier_preparer.quote(name)
            if connection.execute(text(f"SELECT 1 FROM {quoted} LIMIT 1")).first():
                return False
    return True


def main():
    require_local_seed_environment()
    if not database_is_empty():
        print("Existing application data detected: skipping ALL synthetic seed/enrichment steps.")
        return
    for name in SCRIPTS:
        subprocess.run([sys.executable, str(ROOT / "samples" / name)], cwd=ROOT, check=True)
    print("Initialized empty local synthetic corpus.")


if __name__ == "__main__":
    main()
