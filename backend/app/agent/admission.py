"""Short application DB transactions, never held while contacting a model."""
from sqlalchemy import false, func, select, text, update

from backend.app.core.clock import utc_now
from backend.app.db.application_models import AgentBusinessTask, AgentRunGrant


def now(db=None):
    """All PostgreSQL workers use the primary clock, independent of host skew."""
    if db is not None and db.get_bind().dialect.name == "postgresql":
        return db.scalar(select(func.timezone("UTC", func.clock_timestamp())))
    return utc_now()


def lock(db, *, grants=False):
    """Serialize count + write and lease extension in each admission pool.

    PostgreSQL UPDATE subqueries alone cannot exclude a concurrent admission
    on a *different* row. Read Committed obtains a fresh snapshot after waiting.
    SQLite acquires its sole writer reservation before any capacity reads.
    """
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        if db.scalar(text("SHOW transaction_isolation")) != "read committed":
            raise RuntimeError("Agent admission requires READ COMMITTED")
        db.execute(select(func.pg_advisory_xact_lock(721264, 29 if grants else 28)))
    elif dialect == "sqlite":
        model = AgentRunGrant if grants else AgentBusinessTask
        column = model.activated_at if grants else model.version
        db.execute(update(model).where(false()).values({column: column})
                   .execution_options(synchronize_session=False))
    else:
        raise RuntimeError("Unsupported Agent admission database")
