from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import Index, engine_from_config, pool, text

from backend.app.core.config import DATABASE_URL
from backend.app.db.models import Base
from backend.app.db import application_models, metric_models, organization_models, report_models  # noqa: F401

config = context.config
config.set_main_option("sqlalchemy.url", DATABASE_URL.replace("%", "%%"))
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_configured() -> None:
    # Both "alembic check" and "revision --autogenerate" pass a RevisionContext.
    # Keep upgrade imports frozen: 0001/0002 call Base.metadata.create_all()
    # and 0003 unconditionally creates rel_column_lineage. Loading that model
    # during those upgrades would make bootstrapping an empty database fail.
    if context.get_context().opts.get("revision_context") is not None:
        from backend.app.db import inventory_models, registry_models, metric_case_models  # noqa: F401
        from backend.app.db import agent_policy_models, correction_models, guidance_models, lineage_models, metadata_contract_models, work_models  # noqa: F401

        # 0005 manages this partial unique index directly. Represent it in
        # comparison metadata rather than filtering out all missing indexes.
        turns = target_metadata.tables["sys_agent_turn"]
        if not any(index.name == "uq_agent_one_open_turn" for index in turns.indexes):
            pending = text("status IN ('queued','running','cancel_requested')")
            Index("uq_agent_one_open_turn", turns.c.conversation_id, unique=True,
                  sqlite_where=pending, postgresql_where=pending)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_offline() -> None:
    context.configure(url=DATABASE_URL, target_metadata=target_metadata, literal_binds=True, compare_type=True)
    run_configured()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section) or {},
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        run_configured()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
