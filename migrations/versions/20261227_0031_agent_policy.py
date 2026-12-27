"""Opt-in Agent policy and versioned workplace views. Never classify historical data implicitly."""
from alembic import op
import sqlalchemy as sa

revision = "20261227_0031"
down_revision = "20261225_0030"
branch_labels = None
depends_on = None


def _scope(primary=False):
    return [sa.Column(k, sa.String(36), primary_key=primary, nullable=False) for k in ("tenant_id", "department_id")]


def _department():
    return sa.ForeignKeyConstraint(["tenant_id", "department_id"], ["sys_department.tenant_id", "sys_department.id"])


def _membership():
    return sa.ForeignKeyConstraint(["user_id", "tenant_id"], ["sys_membership.user_id", "sys_membership.tenant_id"])


def _approval():
    return [sa.Column("author_id", sa.Integer(), sa.ForeignKey("sys_user.id"), nullable=False),
            sa.Column("reviewer_id", sa.Integer(), sa.ForeignKey("sys_user.id")),
            sa.Column("status", sa.String(16), nullable=False)]


def upgrade():
    existing = set(sa.inspect(op.get_bind()).get_table_names())
    if "sys_agent_tool_grant" not in existing:
        op.create_table("sys_agent_tool_grant", *_scope(True),
                        sa.Column("user_id", sa.Integer(), primary_key=True),
                        sa.Column("tools", sa.String(256), nullable=False),
                        sa.Column("expires_at", sa.DateTime()),
                        sa.Column("revision", sa.String(36), nullable=False), _department(), _membership())
    if "sys_agent_classification" not in existing:
        op.create_table("sys_agent_classification", *_scope(True),
                        sa.Column("dataset_id", sa.String(32), sa.ForeignKey("ast_dataset.asset_id"), primary_key=True),
                        sa.Column("field_id", sa.String(40), primary_key=True),
                        sa.Column("level", sa.String(16), nullable=False),
                        sa.Column("revision", sa.String(36), nullable=False), _department(),
                        sa.CheckConstraint("level IN ('unclassified','business','technical','restricted')"))
    if "sys_agent_restricted_approval" not in existing:
        op.create_table("sys_agent_restricted_approval",
                        sa.Column("id", sa.String(36), primary_key=True), *_scope(),
                        sa.Column("user_id", sa.Integer(), nullable=False),
                        sa.Column("dataset_id", sa.String(32), nullable=False),
                        sa.Column("field_id", sa.String(40), nullable=False),
                        sa.Column("classification_revision", sa.String(36), nullable=False),
                        sa.Column("expires_at", sa.DateTime(), nullable=False),
                        *_approval(), _membership(),
                        sa.ForeignKeyConstraint(["tenant_id", "department_id", "dataset_id", "field_id"],
                                                ["sys_agent_classification." + k for k in
                                                 ("tenant_id", "department_id", "dataset_id", "field_id")]),
                        sa.CheckConstraint("status IN ('pending','approved','rejected','revoked')"),
                        sa.CheckConstraint("author_id <> user_id AND reviewer_id <> author_id AND reviewer_id <> user_id"),
                        sa.CheckConstraint("status <> 'approved' OR reviewer_id IS NOT NULL"))
        op.create_index("ix_agent_restricted_scope", "sys_agent_restricted_approval",
                        ["tenant_id", "department_id", "user_id", "status"])
    if "sys_agent_profile_version" not in existing:
        op.create_table("sys_agent_profile_version", sa.Column("id", sa.String(36), primary_key=True),
                        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("sys_tenant.id"), nullable=False),
                        sa.Column("profile", sa.String(24), nullable=False),
                        sa.Column("version", sa.Integer(), nullable=False),
                        sa.Column("base_version", sa.Integer(), nullable=False),
                        sa.Column("restored_from", sa.Integer()),
                        *(sa.Column(k, sa.String(24), nullable=False) for k in ("focus", "layout", "example")),
                        *_approval(), sa.UniqueConstraint("tenant_id", "profile", "version"),
                        sa.CheckConstraint("status IN ('pending','published','rejected')"),
                        sa.CheckConstraint("version > base_version AND base_version > 0 AND author_id <> reviewer_id"),
                        sa.CheckConstraint("status <> 'published' OR reviewer_id IS NOT NULL"))


def downgrade():
    raise RuntimeError("Disable Agent V2 and restore the verified pre-upgrade backup to retain policy history.")
