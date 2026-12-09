"""Shared application login admission."""
from alembic import op

revision = "20261209_0019"
down_revision = "20261209_0018"
branch_labels = None
depends_on = None


def upgrade():
    from backend.app.db.application_models import LoginThrottleBucket
    LoginThrottleBucket.__table__.create(op.get_bind(), checkfirst=True)


def downgrade():
    op.drop_table("sys_login_throttle")
