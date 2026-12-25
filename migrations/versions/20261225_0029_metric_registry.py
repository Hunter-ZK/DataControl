"""Organization-scoped metric versions, fixed-form ADS coordinates and versioned dependencies."""
import sqlalchemy as sa
from alembic import op

revision = "20261225_0029"
down_revision = "20261224_0028"
branch_labels = None
depends_on = None


def upgrade():
    existing = set(sa.inspect(op.get_bind()).get_table_names())
    if "biz_scoped_metric" not in existing:
        op.create_table("biz_scoped_metric",
                        sa.Column("id", sa.String(36), primary_key=True),
                        sa.Column("tenant_id", sa.String(36), nullable=False),
                        sa.Column("department_id", sa.String(36), nullable=False),
                        sa.Column("code", sa.String(64), nullable=False),
                        sa.ForeignKeyConstraint(["tenant_id", "department_id"],
                                                ["sys_department.tenant_id", "sys_department.id"]),
                        sa.UniqueConstraint("tenant_id", "department_id", "code"))
    if "biz_scoped_metric_version" not in existing:
        op.create_table("biz_scoped_metric_version",
                        sa.Column("id", sa.String(36), primary_key=True),
                        sa.Column("metric_id", sa.String(36), sa.ForeignKey("biz_scoped_metric.id"), nullable=False),
                        sa.Column("version", sa.Integer(), nullable=False),
                        sa.Column("revision", sa.Integer(), nullable=False),
                        sa.Column("status", sa.String(24), nullable=False),
                        sa.Column("name", sa.String(200), nullable=False),
                        sa.Column("topic", sa.String(128), nullable=False),
                        sa.Column("kind", sa.String(16), nullable=False),
                        sa.Column("valid_from", sa.Date(), nullable=False),
                        sa.Column("spec", sa.Text(), nullable=False),
                        sa.Column("author_id", sa.Integer(), sa.ForeignKey("sys_user.id"), nullable=False),
                        sa.Column("reviewer_id", sa.Integer(), sa.ForeignKey("sys_user.id")),
                        sa.Column("publisher_id", sa.Integer(), sa.ForeignKey("sys_user.id")),
                        sa.Column("review_note", sa.Text(), nullable=False),
                        sa.Column("published_at", sa.DateTime()),
                        sa.UniqueConstraint("metric_id", "version"),
                        sa.CheckConstraint("revision > 0 AND version > 0"),
                        sa.CheckConstraint("author_id <> reviewer_id AND publisher_id <> author_id AND publisher_id <> reviewer_id"),
                        sa.CheckConstraint("status IN ('DRAFT','PENDING_REVIEW','APPROVED','REJECTED','PUBLISHED','WITHDRAWN')"))
        op.create_index("ix_scoped_metric_timeline", "biz_scoped_metric_version", ["metric_id","valid_from","version"])
    if "biz_metric_binding" not in existing:
        op.create_table("biz_metric_binding",
                        sa.Column("version_id", sa.String(36), sa.ForeignKey("biz_scoped_metric_version.id"), primary_key=True),
                        sa.Column("ordinal", sa.Integer(), primary_key=True),
                        sa.Column("dataset_id", sa.String(32), sa.ForeignKey("ast_dataset.asset_id"), nullable=False),
                        sa.Column("column_id", sa.String(40), sa.ForeignKey("ast_column.asset_id"), nullable=False),
                        sa.Column("table_name", sa.String(180), nullable=False),
                        sa.Column("column_name", sa.String(128), nullable=False),
                        sa.Column("field_type", sa.String(128), nullable=False),
                        sa.Column("report_version_id", sa.String(36), sa.ForeignKey("biz_report_version.id")),
                        *(sa.Column(k, sa.String(64), nullable=False)
                          for k in ("form_code", "form_version", "item_code", "position")))
        op.create_index("ix_biz_metric_binding_dataset_id", "biz_metric_binding", ["dataset_id"])
        op.create_index("ix_metric_form", "biz_metric_binding", ["form_code", "form_version", "position"])
    if "rel_metric_dependency" not in existing:
        op.create_table("rel_metric_dependency",
                        *(sa.Column(k, sa.String(36), sa.ForeignKey("biz_scoped_metric_version.id"), primary_key=True)
                          for k in ("version_id", "input_id")),
                        sa.CheckConstraint("version_id <> input_id"))


def downgrade():
    raise RuntimeError("Preserve metric approvals and result lineage. Restore a verified pre-upgrade backup.")
