"""Associate each business rule version with existing Portal assets."""
from alembic import op
import sqlalchemy as sa

revision = "20261208_0010"
down_revision = "20261208_0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if not sa.inspect(op.get_bind()).has_table("biz_business_rule_asset"):
        op.create_table(
            "biz_business_rule_asset",
            sa.Column("rule_id", sa.Integer(), sa.ForeignKey("biz_business_rule.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("asset_type", sa.String(24), primary_key=True),
            sa.Column("asset_id", sa.String(40), primary_key=True),
        )
    indexes = {x["name"] for x in sa.inspect(op.get_bind()).get_indexes("biz_business_rule_asset")}
    if "ix_biz_business_rule_asset_asset_id" not in indexes:
        op.create_index("ix_biz_business_rule_asset_asset_id", "biz_business_rule_asset", ["asset_id"])


def downgrade() -> None:
    if sa.inspect(op.get_bind()).has_table("biz_business_rule_asset"):
        op.drop_table("biz_business_rule_asset")
