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


if engine.dialect.name == "sqlite":
    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(connection, _record):
        cursor = connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys = ON")
            if cursor.execute("PRAGMA foreign_keys").fetchone() != (1,):
                raise RuntimeError("SQLite foreign key enforcement unavailable")
        finally:
            cursor.close()


SessionLocal = sessionmaker(engine, expire_on_commit=False)
