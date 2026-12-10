"""Tenant-scoped provisioning audit."""
from alembic import op

revision = "20261209_0022"
down_revision = "20261209_0021"
branch_labels = None
depends_on = None


def upgrade():
    from backend.app.db.organization_models import OrganizationAudit
    OrganizationAudit.__table__.create(op.get_bind(), checkfirst=True)


def downgrade():
    raise RuntimeError("Restore a verified backup to roll back organization audit")
