"""Application database transaction-level knowledge revision, including direct import writes."""
from alembic import op
import sqlalchemy as sa

revision = "20261209_0018"
down_revision = "20261209_0017"
branch_labels = None
depends_on = None

TABLES = (
    "ast_catalog", "ast_dataset", "ast_column", "ast_tag", "ast_dataset_tag",
    "ast_change_log", "ast_common_sql", "ast_common_sql_dataset",
    "rel_table_lineage", "rel_column_lineage", "biz_stat_system", "biz_metric",
    "std_category", "std_code_table", "std_code_value", "std_data_standard",
    "std_word_root", "biz_business_rule", "biz_business_rule_asset",
)


def upgrade():
    from backend.app.db.application_models import KnowledgeEpoch
    bind = op.get_bind()
    pg = bind.dialect.name == "postgresql"
    if not pg and bind.dialect.name != "sqlite":
        raise RuntimeError("Knowledge revision requires SQLite or PostgreSQL")
    KnowledgeEpoch.__table__.create(bind, checkfirst=True)
    bind.execute(sa.text("INSERT INTO sys_knowledge_epoch (id, revision) VALUES (1, 1) "
                         "ON CONFLICT (id) DO NOTHING"))
    if pg:
        op.execute("""
        CREATE FUNCTION dc_bump_epoch() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            UPDATE sys_knowledge_epoch SET revision = revision + 1 WHERE id = 1;
            IF NOT FOUND THEN RAISE EXCEPTION 'Missing knowledge epoch'; END IF;
            RETURN NULL;
        END
        $$""")
    if "knowledge_revision" not in {c["name"] for c in sa.inspect(bind).get_columns("sys_agent_run_grant")}:
        op.add_column("sys_agent_run_grant", sa.Column("knowledge_revision", sa.Integer(), nullable=True))
    present = set(sa.inspect(bind).get_table_names())
    for table in TABLES:
        if table not in present:
            continue
        if pg:
            op.execute(f"CREATE TRIGGER dc_epoch_{table} AFTER INSERT OR UPDATE OR DELETE OR TRUNCATE "
                       f"ON {table} FOR EACH STATEMENT EXECUTE FUNCTION dc_bump_epoch()")
            continue
        for event in ("INSERT", "UPDATE", "DELETE"):
            op.execute(f"CREATE TRIGGER IF NOT EXISTS dc_epoch_{table}_{event.lower()} AFTER {event} ON {table} "
                       "BEGIN UPDATE sys_knowledge_epoch SET revision = revision + 1 WHERE id = 1; END")


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        for table in TABLES:
            op.execute(f"DROP TRIGGER IF EXISTS dc_epoch_{table} ON {table}")
        op.execute("DROP FUNCTION dc_bump_epoch()")
        op.drop_column("sys_agent_run_grant", "knowledge_revision")
        op.drop_table("sys_knowledge_epoch")
        return
    for table in TABLES:
        for event in ("insert", "update", "delete"):
            op.execute(f"DROP TRIGGER IF EXISTS dc_epoch_{table}_{event}")
    with op.batch_alter_table("sys_agent_run_grant") as batch:
        batch.drop_column("knowledge_revision")
    op.drop_table("sys_knowledge_epoch")
