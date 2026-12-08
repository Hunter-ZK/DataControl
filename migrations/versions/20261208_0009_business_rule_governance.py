"""Persist versioned business rules with explicit review and publication states.

Revision ID: 20261208_0009
Revises: 20261029_0008
"""
from alembic import op
import sqlalchemy as sa

revision = "20261208_0009"
down_revision = "20261029_0008"
branch_labels = None
depends_on = None

TABLE = "biz_business_rule"


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table(TABLE):
        op.create_table(
            TABLE,
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("rule_code", sa.String(length=64), nullable=False),
            sa.Column("version", sa.Integer(), nullable=False),
            sa.Column("rule_name", sa.String(length=200), nullable=False),
            sa.Column("rule_type", sa.String(length=32), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("keywords", sa.String(length=1000), nullable=False, server_default=""),
            sa.Column("scope_desc", sa.Text(), nullable=False, server_default=""),
            sa.Column("source_ref", sa.String(length=500), nullable=True),
            sa.Column("owner_dept", sa.String(length=128), nullable=True),
            sa.Column("status", sa.String(length=24), nullable=False, server_default="DRAFT"),
            sa.Column("created_by", sa.Integer(), sa.ForeignKey("sys_user.id"), nullable=True),
            sa.Column("submitted_by", sa.Integer(), sa.ForeignKey("sys_user.id"), nullable=True),
            sa.Column("submitted_at", sa.DateTime(), nullable=True),
            sa.Column("reviewed_by", sa.Integer(), sa.ForeignKey("sys_user.id"), nullable=True),
            sa.Column("reviewed_at", sa.DateTime(), nullable=True),
            sa.Column("review_note", sa.Text(), nullable=True),
            sa.Column("published_by", sa.Integer(), sa.ForeignKey("sys_user.id"), nullable=True),
            sa.Column("published_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("rule_code", "version", name="uq_biz_business_rule_code_version"),
        )

    inspector = sa.inspect(bind)
    indexes = {item["name"] for item in inspector.get_indexes(TABLE)}
    if "ix_biz_business_rule_rule_code" not in indexes:
        op.create_index("ix_biz_business_rule_rule_code", TABLE, ["rule_code"])
    if "ix_biz_business_rule_status" not in indexes:
        op.create_index("ix_biz_business_rule_status", TABLE, ["status"])


def downgrade() -> None:
    bind = op.get_bind()
    if sa.inspect(bind).has_table(TABLE):
        indexes = {item["name"] for item in sa.inspect(bind).get_indexes(TABLE)}
        for name in ("ix_biz_business_rule_status", "ix_biz_business_rule_rule_code"):
            if name in indexes:
                op.drop_index(name, table_name=TABLE)
        op.drop_table(TABLE)
