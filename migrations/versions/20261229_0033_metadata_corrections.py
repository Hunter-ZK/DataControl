"""Add a scoped metadata correction inbox. No permissions granted on upgrade."""
from alembic import op
import sqlalchemy as sa

revision = "20261229_0033"
down_revision = "20261227_0032"
branch_labels = None
depends_on = None


def verify_existing(inspector):
    """A bootstrap may have created this table. Never stamp a partial upgrade."""
    name = "biz_metadata_correction"
    columns = {c["name"]: c for c in inspector.get_columns(name)}
    required = {
        "id": (sa.String, 36), "tenant_id": (sa.String, 36), "department_id": (sa.String, 36),
        "author_id": (sa.Integer, None), "kind": (sa.String, 12), "target_id": (sa.String, 64),
        "dataset_id": (sa.String, 32), "status": (sa.String, 12), "revision": (sa.Integer, None),
        "updated_at": (sa.DateTime, None), "attribute": (sa.String, 64),
        **{k: (sa.Text, None) for k in ("label", "description", "proposal", "events")},
    }
    keys = {(tuple(k["constrained_columns"]), k["referred_table"], tuple(k["referred_columns"]))
            for k in inspector.get_foreign_keys(name)}
    indexes = {i["name"]: i["column_names"] for i in inspector.get_indexes(name) if not i["unique"]}
    checks = [c["sqltext"].lower() for c in inspector.get_check_constraints(name)]
    if (columns.keys() != required.keys()
            or any(not isinstance(columns[k]["type"], kind)
                   or getattr(columns[k]["type"], "length", None) != length
                   or columns[k]["nullable"] != (k == "dataset_id")
                   for k, (kind, length) in required.items())
            or inspector.get_pk_constraint(name)["constrained_columns"] != ["id"]
            or (("tenant_id", "department_id"), "sys_department", ("tenant_id", "id")) not in keys
            or (("author_id",), "sys_user", ("id",)) not in keys
            or indexes.get("ix_correction_inbox") != ["tenant_id", "department_id", "status", "updated_at"]
            or indexes.get("ix_correction_author") != ["author_id", "updated_at"]
            or not any(all(t in sql for t in ("status", "open", "answered", "closed", "revision")) for sql in checks)):
        raise RuntimeError("Incompatible biz_metadata_correction table. Verify the snapshot before upgrade.")


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if "biz_metadata_correction" in inspector.get_table_names():
        verify_existing(inspector)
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
