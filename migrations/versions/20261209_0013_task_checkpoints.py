"""Versioned task plan checkpoints; preserve existing general tasks."""
from alembic import op
import sqlalchemy as sa

revision = "20261209_0013"
down_revision = "20261209_0012"
branch_labels = None
depends_on = None


def upgrade():
    from backend.app.db.application_models import AgentTaskCheckpoint
    bind = op.get_bind()
    columns = {c["name"] for c in sa.inspect(bind).get_columns("sys_agent_business_task")}
    if "task_type" not in columns:
        op.add_column("sys_agent_business_task", sa.Column("task_type", sa.String(24),
                      nullable=False, server_default="general"))
    if "plan_revision" not in columns:
        op.add_column("sys_agent_business_task", sa.Column("plan_revision", sa.Integer(),
                      nullable=False, server_default="1"))
    AgentTaskCheckpoint.__table__.create(bind, checkfirst=True)


def downgrade():
    op.drop_table("sys_agent_task_checkpoint")
    with op.batch_alter_table("sys_agent_business_task") as batch:
        batch.drop_column("plan_revision")
        batch.drop_column("task_type")
