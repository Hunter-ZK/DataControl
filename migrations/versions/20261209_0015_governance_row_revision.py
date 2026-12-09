"""Separate optimistic row revision from published knowledge version."""
from alembic import op
import sqlalchemy as sa

revision = "20261209_0015"
down_revision = "20261209_0014"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    for table in ("biz_business_rule", "ast_common_sql"):
        if "row_revision" not in {c["name"] for c in sa.inspect(bind).get_columns(table)}:
            op.add_column(table, sa.Column("row_revision", sa.Integer(),
                          nullable=False, server_default="1"))


def downgrade():
    for table in ("biz_business_rule", "ast_common_sql"):
        with op.batch_alter_table(table) as batch:
            batch.drop_column("row_revision")
