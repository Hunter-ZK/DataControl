"""Managed account initial/reset password state."""
import sqlalchemy as sa
from alembic import op

revision = "20261209_0021"
down_revision = "20261209_0020"
branch_labels = None
depends_on = None


def upgrade():
    if "must_change_password" not in {x["name"] for x in sa.inspect(op.get_bind()).get_columns("sys_membership")}:
        op.add_column("sys_membership", sa.Column("must_change_password", sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade():
    raise RuntimeError("Restore a verified backup to roll back managed accounts")
