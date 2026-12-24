"""Scoped report identity, definition history, decisions and correction cases."""

from alembic import op
import sqlalchemy as sa

revision = "20261224_0025"
down_revision = "20261224_0024"
branch_labels = None
depends_on = None


def upgrade():
    # 0001 calls current Base.metadata.create_all on new installations.
    # Pin the definitions here for real upgrades from older 0024 releases.
    bind = op.get_bind()
    existing = set(sa.inspect(bind).get_table_names())
    if "biz_report_item" not in existing:
        op.create_table(
            "biz_report_item",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("tenant_id", sa.String(length=36), nullable=False),
            sa.Column("department_id", sa.String(length=36), nullable=False),
            sa.Column("report_code", sa.String(length=64), nullable=False),
            sa.Column("item_code", sa.String(length=64), nullable=False),
            sa.ForeignKeyConstraint(
                ["tenant_id", "department_id"], ["sys_department.tenant_id", "sys_department.id"]
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("tenant_id", "department_id", "report_code", "item_code"),
        )
    if "biz_report_version" not in existing:
        op.create_table(
            "biz_report_version",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("item_id", sa.String(length=36), nullable=False),
            sa.Column("version", sa.Integer(), nullable=False),
            sa.Column("revision", sa.Integer(), nullable=False),
            sa.Column("status", sa.String(length=24), nullable=False),
            sa.Column("topic", sa.String(length=128), nullable=False),
            sa.Column("report_name", sa.String(length=160), nullable=False),
            sa.Column("form_version", sa.String(length=64), nullable=False),
            sa.Column("position", sa.String(length=64), nullable=False),
            sa.Column("name", sa.String(length=160), nullable=False),
            sa.Column("definition", sa.Text(), nullable=False),
            sa.Column("geography", sa.String(length=160), nullable=False),
            sa.Column("unit", sa.String(length=64), nullable=False),
            sa.Column("grain", sa.String(length=160), nullable=False),
            sa.Column("aggregation", sa.String(length=512), nullable=False),
            sa.Column("filters", sa.Text(), nullable=False),
            sa.Column("null_policy", sa.String(length=512), nullable=False),
            sa.Column("join_contract", sa.Text(), nullable=False),
            sa.Column("reconciliation", sa.Text(), nullable=False),
            sa.Column("source_title", sa.String(length=300), nullable=False),
            sa.Column("source_clause", sa.Text(), nullable=False),
            sa.Column("predecessor_ids", sa.Text(), nullable=False),
            sa.Column("dataset_id", sa.String(length=32), nullable=False),
            sa.Column("table_name", sa.String(length=180), nullable=False),
            sa.Column("column_id", sa.String(length=40), nullable=False),
            sa.Column("column_name", sa.String(length=128), nullable=False),
            sa.Column("valid_from", sa.Date(), nullable=False),
            sa.Column("valid_to", sa.Date(), nullable=True),
            sa.Column("author_id", sa.Integer(), nullable=False),
            sa.Column("reviewer_id", sa.Integer(), nullable=True),
            sa.Column("publisher_id", sa.Integer(), nullable=True),
            sa.Column("review_note", sa.Text(), nullable=False),
            sa.Column("withdrawal_note", sa.Text(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.Column("published_at", sa.DateTime(), nullable=True),
            sa.Column("superseded_at", sa.DateTime(), nullable=True),
            sa.Column("withdrawn_at", sa.DateTime(), nullable=True),
            sa.CheckConstraint(
                "status IN ('DRAFT','PENDING_REVIEW','REJECTED','APPROVED','PUBLISHED','SUPERSEDED','WITHDRAWN')"
            ),
            sa.CheckConstraint(
                "status NOT IN ('PUBLISHED','SUPERSEDED','WITHDRAWN') OR (published_at IS NOT NULL AND publisher_id IS NOT NULL AND reviewer_id IS NOT NULL)"
            ),
            sa.CheckConstraint(
                "author_id <> reviewer_id AND author_id <> publisher_id AND reviewer_id <> publisher_id"
            ),
            sa.CheckConstraint("valid_to IS NULL OR valid_to > valid_from"),
            sa.CheckConstraint("version > 0 AND revision > 0"),
            sa.ForeignKeyConstraint(["author_id"], ["sys_user.id"]),
            sa.ForeignKeyConstraint(["column_id"], ["ast_column.asset_id"]),
            sa.ForeignKeyConstraint(["dataset_id"], ["ast_dataset.asset_id"]),
            sa.ForeignKeyConstraint(["item_id"], ["biz_report_item.id"]),
            sa.ForeignKeyConstraint(["publisher_id"], ["sys_user.id"]),
            sa.ForeignKeyConstraint(["reviewer_id"], ["sys_user.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("item_id", "version"),
        )
        op.create_index(
            "ix_report_asset", "biz_report_version", ["dataset_id", "column_id"], unique=False
        )
        op.create_index(
            "ix_report_timeline",
            "biz_report_version",
            ["item_id", "valid_from", "published_at"],
            unique=False,
        )
        op.create_index(
            "uq_report_pending",
            "biz_report_version",
            ["item_id"],
            unique=True,
            sqlite_where=sa.text("status IN ('DRAFT','PENDING_REVIEW','REJECTED','APPROVED')"),
            postgresql_where=sa.text("status IN ('DRAFT','PENDING_REVIEW','REJECTED','APPROVED')"),
        )
        op.create_index(
            "uq_report_start",
            "biz_report_version",
            ["item_id", "valid_from"],
            unique=True,
            sqlite_where=sa.text("status = 'PUBLISHED'"),
            postgresql_where=sa.text("status = 'PUBLISHED'"),
        )
    if "biz_report_decision" not in existing:
        op.create_table(
            "biz_report_decision",
            sa.Column("version_id", sa.String(length=36), nullable=False),
            sa.Column("revision", sa.Integer(), nullable=False),
            sa.Column("actor_id", sa.Integer(), nullable=False),
            sa.Column("action", sa.String(length=32), nullable=False),
            sa.Column("note", sa.Text(), nullable=False),
            sa.Column("recorded_at", sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(["actor_id"], ["sys_user.id"]),
            sa.ForeignKeyConstraint(["version_id"], ["biz_report_version.id"]),
            sa.PrimaryKeyConstraint("version_id", "revision"),
        )
    if "biz_report_issue" not in existing:
        op.create_table(
            "biz_report_issue",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("version_id", sa.String(length=36), nullable=False),
            sa.Column("revision", sa.Integer(), nullable=False),
            sa.Column("reporter_id", sa.Integer(), nullable=False),
            sa.Column("reason", sa.Text(), nullable=False),
            sa.Column("status", sa.String(length=16), nullable=False),
            sa.Column("period", sa.Date(), nullable=False),
            sa.Column("resolution", sa.Text(), nullable=False),
            sa.Column("resolved_version_id", sa.String(length=36), nullable=True),
            sa.Column("resolver_id", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("resolved_at", sa.DateTime(), nullable=True),
            sa.CheckConstraint("status IN ('OPEN','RESOLVED')"),
            sa.ForeignKeyConstraint(["reporter_id"], ["sys_user.id"]),
            sa.ForeignKeyConstraint(["resolved_version_id"], ["biz_report_version.id"]),
            sa.ForeignKeyConstraint(["resolver_id"], ["sys_user.id"]),
            sa.ForeignKeyConstraint(["version_id"], ["biz_report_version.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            "ix_report_issue_reporter",
            "biz_report_issue",
            ["reporter_id", "created_at"],
            unique=False,
        )
        op.create_index(
            "uq_report_issue_open",
            "biz_report_issue",
            ["version_id", "reporter_id", "period"],
            unique=True,
            sqlite_where=sa.text("status = 'OPEN'"),
            postgresql_where=sa.text("status = 'OPEN'"),
        )

    # Draft changes must not evict ongoing work. Publication, supersession,
    # withdrawal, deletion and out-of-band edits to published facts do.
    if bind.dialect.name == "postgresql":
        op.execute("""
            CREATE FUNCTION dc_report_epoch() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                IF (TG_OP <> 'INSERT' AND OLD.published_at IS NOT NULL)
                   OR (TG_OP <> 'DELETE' AND NEW.published_at IS NOT NULL) THEN
                    UPDATE sys_knowledge_epoch SET revision = revision + 1 WHERE id = 1;
                    IF NOT FOUND THEN RAISE EXCEPTION 'Missing knowledge epoch'; END IF;
                END IF;
                RETURN NULL;
            END
            $$""")
        op.execute(
            "CREATE TRIGGER dc_epoch_report AFTER INSERT OR UPDATE OR DELETE "
            "ON biz_report_version FOR EACH ROW EXECUTE FUNCTION dc_report_epoch()"
        )
        op.execute(
            "CREATE TRIGGER dc_epoch_report_truncate AFTER TRUNCATE "
            "ON biz_report_version FOR EACH STATEMENT EXECUTE FUNCTION dc_bump_epoch()"
        )
        op.execute(
            "CREATE TRIGGER dc_epoch_report_item AFTER UPDATE OR DELETE OR TRUNCATE "
            "ON biz_report_item FOR EACH STATEMENT EXECUTE FUNCTION dc_bump_epoch()"
        )
    elif bind.dialect.name == "sqlite":
        for event, predicate in [
            ("INSERT", "NEW.published_at IS NOT NULL"),
            ("UPDATE", "NEW.published_at IS NOT NULL OR OLD.published_at IS NOT NULL"),
            ("DELETE", "OLD.published_at IS NOT NULL"),
        ]:
            op.execute(
                f"CREATE TRIGGER IF NOT EXISTS dc_epoch_report_{event.lower()} AFTER {event} "
                f"ON biz_report_version WHEN {predicate} BEGIN UPDATE sys_knowledge_epoch "
                "SET revision = revision + 1 WHERE id = 1; END"
            )
        for event in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER IF NOT EXISTS dc_epoch_item_{event.lower()} AFTER {event} "
                "ON biz_report_item BEGIN UPDATE sys_knowledge_epoch "
                "SET revision = revision + 1 WHERE id = 1; END"
            )
    else:
        raise RuntimeError("Report history requires PostgreSQL or SQLite")


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT 1 FROM biz_report_item LIMIT 1")):
        raise RuntimeError("Preserve report decisions and corrections before rollback")
    for name in (
        "biz_report_issue",
        "biz_report_decision",
        "biz_report_version",
        "biz_report_item",
    ):
        op.drop_table(name)
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP FUNCTION dc_report_epoch()")
