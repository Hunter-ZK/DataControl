"""Durable tenant work, replayable state events and single-writer draft versions."""
from alembic import op
import sqlalchemy as sa


revision = "20261224_0027"
down_revision = "20261224_0026"
branch_labels = None
depends_on = None


def upgrade():
    names = set(sa.inspect(op.get_bind()).get_table_names())
    # Empty 0001 installations use the current ORM. Existing 0026 installations
    # need a complete migration independent of later ORM edits.
    if "sys_scoped_work" not in names:
        op.create_table(
            "sys_scoped_work",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.Integer, sa.ForeignKey("sys_user.id"), nullable=False),
            *(sa.Column(name, sa.String(size), nullable=False) for name, size in (
                ("tenant_id", 36), ("department_id", 36), ("dataset_id", 32),
                ("request_key", 36), ("request_hash", 64), ("kind", 24),
                ("question", 500), ("source_hash", 64), ("status", 24))),
            sa.Column("plan", sa.Text, nullable=False),
            *(sa.Column(name, sa.Integer, nullable=False) for name in ("version", "revision", "attempt")),
            sa.Column("error", sa.String(240)),
            sa.Column("lease_until", sa.DateTime),
            *(sa.Column(name, sa.DateTime, nullable=False)
              for name in ("available_at", "created_at", "updated_at")),
            sa.UniqueConstraint("user_id", "request_key", name="uq_work_request"),
        )
        op.create_index("ix_work_claim", "sys_scoped_work", ["status", "available_at", "id"])
        op.create_index("ix_work_limit", "sys_scoped_work", ["tenant_id", "user_id", "status"])
        op.create_index("ix_work_owner", "sys_scoped_work", ["user_id", "updated_at"])
    if "sys_scoped_work_event" not in names:
        op.create_table(
            "sys_scoped_work_event",
            sa.Column("task_id", sa.String(36), sa.ForeignKey("sys_scoped_work.id"), primary_key=True),
            sa.Column("seq", sa.Integer, primary_key=True),
            sa.Column("status", sa.String(24), nullable=False),
            sa.Column("message", sa.String(240), nullable=False),
            sa.Column("at", sa.DateTime, nullable=False),
            sa.Column("request_key", sa.String(36)),
            sa.Column("request_hash", sa.String(64)),
            sa.Column("note", sa.String(500)),
            sa.UniqueConstraint("task_id", "request_key", name="uq_work_decision"),
        )
    if "sys_scoped_work_artifact" not in names:
        op.create_table(
            "sys_scoped_work_artifact",
            sa.Column("task_id", sa.String(36), sa.ForeignKey("sys_scoped_work.id"), primary_key=True),
            sa.Column("revision", sa.Integer, primary_key=True),
            sa.Column("source_hash", sa.String(64), nullable=False),
            sa.Column("payload", sa.Text, nullable=False),
            sa.Column("content_hash", sa.String(64), nullable=False),
            sa.Column("at", sa.DateTime, nullable=False),
        )


def downgrade():
    raise RuntimeError("Preserve work, decisions and evidence. Restore a reconciled backup.")
