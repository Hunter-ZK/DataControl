"""References for short-lived, user-owned guidance and clarification."""
from alembic import op
import sqlalchemy as sa

revision = "20261224_0026"
down_revision = "20261224_0025"
branch_labels = None
depends_on = None


def upgrade():
    if sa.inspect(op.get_bind()).has_table("sys_scoped_guidance"):
        return
    op.create_table(
        "sys_scoped_guidance",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("sys_tenant.id"), nullable=False),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("sys_user.id"), nullable=False),
        sa.Column("request_key", sa.String(36), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("intent", sa.String(24), nullable=False),
        sa.Column("period", sa.Date, nullable=False),
        sa.Column("right_period", sa.Date, nullable=False),
        sa.Column("references_json", sa.Text, nullable=False),
        sa.Column("selected", sa.String(36)),
        sa.Column("decision_key", sa.String(36)),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("expires_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("user_id", "request_key", name="uq_guidance_request"))
    op.create_index("ix_guidance_owner", "sys_scoped_guidance", ["tenant_id", "user_id", "created_at"])
    op.create_index("ix_guidance_expiry", "sys_scoped_guidance", ["expires_at"])


def downgrade():
    raise RuntimeError("Preserve decision references and audit history before restoring a reconciled backup")
