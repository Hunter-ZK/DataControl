"""Single-use run activation and durable local execution leases."""
from alembic import op
import sqlalchemy as sa

revision = "20261209_0017"
down_revision = "20261209_0016"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    columns = {c["name"] for c in sa.inspect(bind).get_columns("sys_agent_run_grant")}
    for name in ("activated_at", "execution_lease_until"):
        if name not in columns:
            op.add_column("sys_agent_run_grant", sa.Column(name, sa.DateTime(), nullable=True))
    if "ix_sys_agent_run_grant_execution_lease_until" not in {i["name"] for i in sa.inspect(bind).get_indexes("sys_agent_run_grant")}:
        op.create_index("ix_sys_agent_run_grant_execution_lease_until", "sys_agent_run_grant", ["execution_lease_until"])


def downgrade():
    op.drop_index("ix_sys_agent_run_grant_execution_lease_until", table_name="sys_agent_run_grant")
    with op.batch_alter_table("sys_agent_run_grant") as batch:
        batch.drop_column("execution_lease_until")
        batch.drop_column("activated_at")
