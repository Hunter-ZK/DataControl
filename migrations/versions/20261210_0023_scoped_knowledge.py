"""Department-scoped rule versions; never migrate global rules automatically."""
from alembic import op

revision = "20261210_0023"
down_revision = "20261209_0022"
branch_labels = None
depends_on = None


def upgrade():
    from backend.app.db.organization_models import ScopedKnowledgeRule
    ScopedKnowledgeRule.__table__.create(op.get_bind(), checkfirst=True)


def downgrade():
    raise RuntimeError("Restore a verified backup to roll back scoped knowledge")
