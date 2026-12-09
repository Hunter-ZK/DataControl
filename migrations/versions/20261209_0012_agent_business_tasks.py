"""P3 durable business tasks, immutable attempt artifacts and decisions."""
from alembic import op

revision = "20261209_0012"
down_revision = "20261208_0011"
branch_labels = None
depends_on = None


def upgrade():
    from backend.app.db.application_models import AgentBusinessTask, AgentTaskArtifact, AgentTaskDecision
    for model in (AgentBusinessTask, AgentTaskArtifact, AgentTaskDecision):
        model.__table__.create(op.get_bind(), checkfirst=True)


def downgrade():
    for name in ("sys_agent_task_decision", "sys_agent_task_artifact", "sys_agent_business_task"):
        op.drop_table(name)
