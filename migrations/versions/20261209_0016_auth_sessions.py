"""Server-side sessions and interactive run session binding."""
from alembic import op
import sqlalchemy as sa

revision = "20261209_0016"
down_revision = "20261209_0015"
branch_labels = None
depends_on = None


def upgrade():
    from backend.app.db.application_models import AuthSession
    bind = op.get_bind()
    AuthSession.__table__.create(bind, checkfirst=True)
    if "auth_session_digest" not in {c["name"] for c in sa.inspect(bind).get_columns("sys_agent_run_grant")}:
        op.add_column("sys_agent_run_grant", sa.Column("auth_session_digest", sa.String(64), nullable=True))
        op.create_index("ix_sys_agent_run_grant_auth_session_digest", "sys_agent_run_grant", ["auth_session_digest"])


def downgrade():
    op.drop_index("ix_sys_agent_run_grant_auth_session_digest", table_name="sys_agent_run_grant")
    with op.batch_alter_table("sys_agent_run_grant") as batch:
        batch.drop_column("auth_session_digest")
    op.drop_table("sys_auth_session")
