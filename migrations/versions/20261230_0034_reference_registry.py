"""Authoritative reference metadata. Existing unverified field labels are never auto-published."""
from alembic import op
import sqlalchemy as sa

revision = "20261230_0034"
down_revision = "20261229_0033"
branch_labels = None
depends_on = None

TABLE = "biz_reference_version"
SCOPE = ("tenant_id", "department_id", "kind", "code")
COLUMNS = {
    "id": sa.String(36), "tenant_id": sa.String(36), "department_id": sa.String(36),
    "kind": sa.String(16), "code": sa.String(64), "name": sa.String(200), "domain": sa.String(128),
    "version": sa.Integer(), "revision": sa.Integer(), "status": sa.String(16),
    "valid_from": sa.Date(), "valid_to": sa.Date(), "retirement": sa.Boolean(), "spec": sa.Text(),
    "search_text": sa.Text(), "author_id": sa.Integer(), "reviewer_id": sa.Integer(),
    "publisher_id": sa.Integer(), "review_note": sa.Text(), "published_at": sa.DateTime(), "events": sa.Text(),
}
NULLS = {"valid_to", "reviewer_id", "publisher_id", "published_at"}
USERS = ("author_id", "reviewer_id", "publisher_id")
CHECKS = (
    "kind IN ('standards','codes','definitions')",
    "revision > 0 AND version > 0 AND (valid_to IS NULL OR valid_to > valid_from)",
    "author_id <> reviewer_id AND publisher_id <> author_id AND publisher_id <> reviewer_id",
    "status IN ('DRAFT','PENDING_REVIEW','APPROVED','REJECTED','PUBLISHED')",
    "status <> 'PUBLISHED' OR (reviewer_id IS NOT NULL AND publisher_id IS NOT NULL AND published_at IS NOT NULL)",
)


def verify(inspector):
    cols = {r["name"]: r for r in inspector.get_columns(TABLE)}
    fk = {(tuple(r["constrained_columns"]), r["referred_table"], tuple(r["referred_columns"]))
          for r in inspector.get_foreign_keys(TABLE)}
    if (cols.keys() != COLUMNS.keys()
            or any(not isinstance(cols[k]["type"], type(t)) or cols[k]["nullable"] != (k in NULLS)
                   or getattr(cols[k]["type"], "length", None) != getattr(t, "length", None)
                   for k, t in COLUMNS.items())
            or inspector.get_pk_constraint(TABLE)["constrained_columns"] != ["id"]
            or (SCOPE[:2], "sys_department", ("tenant_id", "id")) not in fk
            or any(((u,), "sys_user", ("id",)) not in fk for u in USERS)
            or not any(r["column_names"] == [*SCOPE, "version"] for r in inspector.get_unique_constraints(TABLE))
            or not any(r["name"] == "ix_reference_timeline" and r["column_names"] == [*SCOPE, "valid_from"]
                       for r in inspector.get_indexes(TABLE))
            or len(inspector.get_check_constraints(TABLE)) != len(CHECKS)):
        raise RuntimeError("Incompatible reference library table. Verify the snapshot before upgrade.")


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table(TABLE):
        verify(inspector)
        return
    op.create_table(TABLE, *(sa.Column(k, t, primary_key=k == "id", nullable=k in NULLS) for k, t in COLUMNS.items()),
                    sa.ForeignKeyConstraint(SCOPE[:2], ["sys_department.tenant_id", "sys_department.id"]),
                    *(sa.ForeignKeyConstraint([k], ["sys_user.id"]) for k in USERS),
                    sa.UniqueConstraint(*SCOPE, "version"), *(sa.CheckConstraint(expr) for expr in CHECKS))
    op.create_index("ix_reference_timeline", TABLE, [*SCOPE, "valid_from"])


def downgrade():
    raise RuntimeError("Restore a verified snapshot including reference history and approvals.")
