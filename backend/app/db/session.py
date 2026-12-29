import os

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.engine import make_url
from backend.app.core.config import DATABASE_URL

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
# Per-process upper bound. Account for every replica and worker in the DB budget.
options = {}
if DATABASE_URL.startswith("postgresql+psycopg:"):
    options = {"pool_size": 8, "max_overflow": 2, "pool_timeout": 3}
    connect_args = {"connect_timeout": 5}
    if "options" not in make_url(DATABASE_URL).query:
        connect_args["options"] = "-c statement_timeout=10000 -c lock_timeout=3000 -c idle_in_transaction_session_timeout=15000"
engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_pre_ping=True, **options)


def _configure_sqlite(connection, _record):
    """Only writable, file-backed application databases need a WAL."""
    cursor = connection.cursor()
    try:
        cursor.execute("PRAGMA busy_timeout = 5000")
        cursor.execute("PRAGMA foreign_keys = ON")
        if cursor.execute("PRAGMA foreign_keys").fetchone() != (1,):
            raise RuntimeError("SQLite foreign key enforcement unavailable")
        if (os.getenv("DATACONTROL_SQLITE_WAL", "1") != "1"
                or engine.url.query.get("mode") == "ro" or engine.url.query.get("immutable") == "1"
                or not cursor.execute("PRAGMA database_list").fetchone()[2]):
            return
        # Do not try to change mode on each checkout while another writer is live.
        if cursor.execute("PRAGMA journal_mode").fetchone() != ("wal",):
            if cursor.execute("PRAGMA journal_mode = WAL").fetchone() != ("wal",):
                raise RuntimeError("SQLite WAL unavailable on application database")
    finally:
        cursor.close()


if engine.dialect.name == "sqlite":
    event.listen(engine, "connect", _configure_sqlite)


SessionLocal = sessionmaker(engine, expire_on_commit=False)
