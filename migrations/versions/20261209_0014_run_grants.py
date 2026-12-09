"""Opaque per-run agent delegation, separate from browser session."""
from alembic import op

revision = "20261209_0014"
down_revision = "20261209_0013"
branch_labels = None
depends_on = None


def upgrade():
    from backend.app.db.application_models import AgentRunGrant
    AgentRunGrant.__table__.create(op.get_bind(), checkfirst=True)


def downgrade():
    op.drop_table("sys_agent_run_grant")
