"""Authorized metric search, daily usage and explicit column primary-key metadata."""
import json

import sqlalchemy as sa
from alembic import op

revision = "20261225_0030"
down_revision = "20261225_0029"
branch_labels = None
depends_on = None


def _add(db, table, *columns):
    known = {col["name"] for col in sa.inspect(db).get_columns(table)}
    for column in columns:
        if column.name not in known:
            op.add_column(table, column)


def upgrade():
    db = op.get_bind()
    if sa.inspect(db).has_table("ast_column"):
        _add(db, "ast_column", sa.Column("is_primary_key", sa.Boolean()))
    _add(db, "biz_scoped_metric_version",
         sa.Column("system_code", sa.String(64), nullable=False, server_default="未分类"),
         sa.Column("behavior", sa.String(16), nullable=False, server_default=""),
         sa.Column("search_text", sa.Text(), nullable=False, server_default=""))
    _add(db, "biz_metric_binding",
         sa.Column("frequency", sa.String(16), nullable=False, server_default=""),
         sa.Column("grain", sa.Text(), nullable=False, server_default=""))
    # Keep the signed-off JSON untouched. Never mix a result's searchable fields
    # with definition text, which remains visible after a source has been revoked.
    keys = ("definition", "formula", "filters", "unit", "geography", "sourceTitle", "sourceClause",
            "aggregation", "nullPolicy")
    rows = db.execute(sa.text("SELECT id,spec FROM biz_scoped_metric_version WHERE behavior = ''"))
    for version_id, raw in rows:
        spec = json.loads(raw)
        db.execute(sa.text("UPDATE biz_scoped_metric_version SET behavior=:behavior, search_text=:terms "
                           "WHERE id=:vid"), dict(vid=version_id, behavior=spec["timeBehavior"],
                                                  terms="\n".join(spec.get(k, "") for k in keys)))
        for i, cell in enumerate(spec.get("results", [])):
            db.execute(sa.text("UPDATE biz_metric_binding SET frequency=:freq, grain=:grain "
                               "WHERE version_id=:vid AND ordinal=:n"),
                       dict(vid=version_id, n=i, freq=cell["frequency"], grain=" × ".join(cell["dimensions"])))
    if not sa.inspect(db).has_table("evt_metric_visit"):
        op.create_table("evt_metric_visit",
                        sa.Column("metric_id", sa.String(36), sa.ForeignKey("biz_scoped_metric.id"), primary_key=True),
                        sa.Column("user_id", sa.Integer(), sa.ForeignKey("sys_user.id"), primary_key=True),
                        sa.Column("visited_on", sa.Date(), primary_key=True),
                        sa.Column("last_viewed_at", sa.DateTime(), nullable=False))
        op.create_index("ix_metric_visit_day", "evt_metric_visit", ["visited_on", "metric_id"])
        op.create_index("ix_metric_visit_recent", "evt_metric_visit", ["user_id", "last_viewed_at"])


def downgrade():
    raise RuntimeError("Restore the verified pre-upgrade backup to preserve field annotations and usage data.")
