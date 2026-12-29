"""Add a scoped metadata correction inbox. No permissions granted on upgrade."""
from alembic import op
import sqlalchemy as sa

revision = "20261229_0033"
down_revision = "20261227_0032"
branch_labels = None
depends_on = None


def upgrade():
    # Tests and legacy fresh bootstraps can load Base.metadata before 0001.
    if "biz_metadata_correction" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "biz_metadata_correction",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("department_id", sa.String(36), nullable=False),
        sa.Column("author_id", sa.Integer(), sa.ForeignKey("sys_user.id"), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("target_id", sa.String(64), nullable=False),
        sa.Column("dataset_id", sa.String(32)),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("attribute", sa.String(64), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("proposal", sa.Text(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("events", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id", "department_id"], ["sys_department.tenant_id", "sys_department.id"]),
        sa.CheckConstraint("status IN ('OPEN','ANSWERED','CLOSED') AND revision > 0"),
    )
    op.create_index("ix_correction_inbox", "biz_metadata_correction",
                    ["tenant_id", "department_id", "status", "updated_at"])
    op.create_index("ix_correction_author", "biz_metadata_correction", ["author_id", "updated_at"])


def downgrade():
    raise RuntimeError("Disable corrections and restore a verified snapshot with its audit history.")
