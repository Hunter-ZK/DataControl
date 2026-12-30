"""Department-reviewed metric reuse cases with immutable requests and decision history."""
from alembic import op
import sqlalchemy as sa

revision = "20261230_0035"
down_revision = "20261230_0034"
branch_labels = None
depends_on = None

TABLE = "biz_metric_case"


def verify_existing(inspector):
    """Reject partial tables left behind by a previous bootstrap."""
    fields = {
        **{k: (sa.String, 36) for k in ("id", "tenant_id", "department_id", "request_id", "source_id", "version_id")},
        **{k: (sa.Integer, None) for k in ("author_id", "reviewer_id", "revision")},
        "title": (sa.String, 120), "method": (sa.String, 12), "status": (sa.String, 12),
        "proposal": (sa.Text, None), "events": (sa.Text, None),
        "period": (sa.Date, None), "updated_at": (sa.DateTime, None),
    }
    found = {row["name"]: row for row in inspector.get_columns(TABLE)}
    refs = {(tuple(f["constrained_columns"]), f["referred_table"], tuple(f["referred_columns"]))
            for f in inspector.get_foreign_keys(TABLE)}
    indexes = {i["name"]: i["column_names"] for i in inspector.get_indexes(TABLE) if not i["unique"]}
    checks = [c["sqltext"].lower() for c in inspector.get_check_constraints(TABLE)]
    if (found.keys() != fields.keys()
            or any(not isinstance(found[k]["type"], t) or getattr(found[k]["type"], "length", None) != size
                   or found[k]["nullable"] != (k in ("reviewer_id", "source_id")) for k, (t, size) in fields.items())
            or inspector.get_pk_constraint(TABLE)["constrained_columns"] != ["id"]
            or not {(("tenant_id", "department_id"), "sys_department", ("tenant_id", "id")),
                    (("version_id",), "biz_scoped_metric_version", ("id",)), (("source_id",), TABLE, ("id",)),
                    (("author_id",), "sys_user", ("id",)), (("reviewer_id",), "sys_user", ("id",))} <= refs
            or not any(i["column_names"] == ["tenant_id", "author_id", "request_id"]
                       for i in inspector.get_unique_constraints(TABLE))
            or indexes.get("ix_metric_case_queue") != ["tenant_id", "department_id", "status", "updated_at"]
            or indexes.get("ix_metric_case_version") != ["version_id"]
            or any(not any(all(k in c for k in group) for c in checks)
                   for group in (("author_id", "reviewer_id", "revision"),
                                 ("pending", "approved", "returned", "retired"), ("direct", "aggregate")))):
        raise RuntimeError("Incompatible biz_metric_case table. Verify the snapshot before upgrade.")


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if TABLE in inspector.get_table_names():
        verify_existing(inspector)
        return
    op.create_table(
        TABLE,
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("department_id", sa.String(36), nullable=False),
        sa.Column("author_id", sa.Integer(), sa.ForeignKey("sys_user.id"), nullable=False),
        sa.Column("request_id", sa.String(36), nullable=False),
        sa.Column("source_id", sa.String(36), sa.ForeignKey(TABLE + ".id")),
        sa.Column("version_id", sa.String(36), sa.ForeignKey("biz_scoped_metric_version.id"), nullable=False),
        sa.Column("period", sa.Date(), nullable=False),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("proposal", sa.Text(), nullable=False),
        sa.Column("method", sa.String(12), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("reviewer_id", sa.Integer(), sa.ForeignKey("sys_user.id")),
        sa.Column("events", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id", "department_id"], ["sys_department.tenant_id", "sys_department.id"]),
        sa.UniqueConstraint("tenant_id", "author_id", "request_id"),
        sa.CheckConstraint("author_id <> reviewer_id AND revision > 0"),
        sa.CheckConstraint("status IN ('PENDING', 'APPROVED', 'RETURNED', 'RETIRED')"),
        sa.CheckConstraint("method IN ('DIRECT', 'AGGREGATE')"),
    )
    op.create_index("ix_metric_case_queue", TABLE, ["tenant_id", "department_id", "status", "updated_at"])
    op.create_index("ix_metric_case_version", TABLE, ["version_id"])


def downgrade():
    op.drop_table(TABLE)
