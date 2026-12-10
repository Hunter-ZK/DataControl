"""Organization identity, scoped roles and dataset ownership."""
from alembic import op

revision = "20261209_0020"
down_revision = "20261209_0019"
branch_labels = None
depends_on = None


def upgrade():
    from backend.app.db.organization_models import (
        Tenant, Department, Membership, ScopedRole, RolePermission, RoleBinding, AssetScope,
    )
    for model in (Tenant, Department, Membership, ScopedRole, RolePermission, RoleBinding, AssetScope):
        model.__table__.create(op.get_bind(), checkfirst=True)


def downgrade():
    raise RuntimeError("Organization migration is forward-only; restore a verified backup to roll back")
