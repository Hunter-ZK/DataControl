"""Add explicit, opt-in metadata contracts. Existing assets remain undeclared."""
from alembic import op
import sqlalchemy as sa

revision = "20261227_0032"
down_revision = "20261227_0031"
branch_labels = None
depends_on = None


def upgrade():
    if "sys_metadata_contract" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "sys_metadata_contract",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("department_id", sa.String(36), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("dataset_id", sa.String(32), sa.ForeignKey("ast_dataset.asset_id"), nullable=False),
        sa.Column("target_id", sa.String(32), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("valid_to", sa.Date()),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("author_id", sa.Integer(), sa.ForeignKey("sys_user.id"), nullable=False),
        sa.Column("reviewer_id", sa.Integer(), sa.ForeignKey("sys_user.id")),
        sa.Column("withdrawn_by", sa.Integer(), sa.ForeignKey("sys_user.id")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("decided_at", sa.DateTime()),
        sa.Column("withdrawn_at", sa.DateTime()),
        sa.ForeignKeyConstraint(["tenant_id", "department_id"], ["sys_department.tenant_id", "sys_department.id"]),
        sa.UniqueConstraint("tenant_id", "department_id", "kind", "dataset_id", "target_id", "version"),
        sa.CheckConstraint("status IN ('pending','approved','rejected','revoked','superseded')"),
        sa.CheckConstraint("kind IN ('dataset','join','template')"),
        sa.CheckConstraint("(kind = 'dataset' AND target_id = '') OR "
                           "(kind <> 'dataset' AND target_id <> '' AND target_id <> dataset_id)"),
        sa.CheckConstraint("valid_to IS NULL OR valid_to > valid_from"),
        sa.CheckConstraint("version > 0 AND reviewer_id <> author_id"),
        sa.CheckConstraint("status = 'pending' OR (reviewer_id IS NOT NULL AND decided_at IS NOT NULL)"),
    )
    op.create_index("ix_metadata_contract_live", "sys_metadata_contract",
                    ["tenant_id", "department_id", "dataset_id", "status"])


def downgrade():
    raise RuntimeError("Disable metadata contracts and restore a verified snapshot, retaining the approval history.")
