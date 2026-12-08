"""Add review metadata to the existing SQL reference catalog."""
from alembic import op
import sqlalchemy as sa

revision = "20261208_0011"
down_revision = "20261208_0010"
branch_labels = None
depends_on = None
TABLE = "ast_common_sql"


def upgrade():
    from backend.app.db.models import CommonSql
    bind = op.get_bind()
    if not sa.inspect(bind).has_table(TABLE):
        CommonSql.__table__.create(bind)
    columns = {x["name"] for x in sa.inspect(bind).get_columns(TABLE)}
    for column in (
        sa.Column("review_status", sa.String(16), nullable=False, server_default="PENDING"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("reviewed_by", sa.Integer(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("review_digest", sa.String(64), nullable=True),
        sa.Column("metric_codes_json", sa.Text(), nullable=True),
    ):
        if column.name not in columns:
            op.add_column(TABLE, column)


def downgrade():
    with op.batch_alter_table(TABLE) as batch:
        for name in ("review_status", "version", "reviewed_by", "reviewed_at",
                     "review_note", "review_digest", "metric_codes_json"):
            batch.drop_column(name)
