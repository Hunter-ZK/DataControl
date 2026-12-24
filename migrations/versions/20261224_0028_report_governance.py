"""Append-only case notices and report transfers. Keep 0027 authors and case IDs."""
from alembic import op
import sqlalchemy as sa

revision = "20261224_0028"
down_revision = "20261224_0027"
branch_labels = None
depends_on = None


def upgrade():
    existing = set(sa.inspect(op.get_bind()).get_table_names())
    columns = sa.inspect(op.get_bind()).get_columns("biz_report_version")
    if "approved_alias" not in {column["name"] for column in columns}:
        op.add_column("biz_report_version", sa.Column("approved_alias", sa.String(128),
                                                       nullable=False, server_default=""))
    if "biz_report_transfer" not in existing:
        op.create_table(
            "biz_report_transfer",
            sa.Column("version_id", sa.String(36), sa.ForeignKey("biz_report_version.id"), primary_key=True),
            sa.Column("revision", sa.Integer, primary_key=True),
            sa.Column("from_id", sa.Integer, sa.ForeignKey("sys_user.id"), nullable=False),
            sa.Column("to_id", sa.Integer, sa.ForeignKey("sys_user.id"), nullable=False),
            sa.CheckConstraint("from_id <> to_id AND revision > 1"),
        )
    if "biz_report_issue_event" not in existing:
        op.create_table(
            "biz_report_issue_event",
            sa.Column("issue_id", sa.String(36), sa.ForeignKey("biz_report_issue.id"), primary_key=True),
            sa.Column("revision", sa.Integer, primary_key=True),
            sa.Column("action", sa.String(24), nullable=False),
            sa.Column("actor_id", sa.Integer, sa.ForeignKey("sys_user.id"), nullable=False),
            sa.Column("recipient_id", sa.Integer, sa.ForeignKey("sys_user.id")),
            sa.Column("due_date", sa.Date),
            sa.Column("note", sa.Text, nullable=False),
            sa.Column("clause", sa.Text),
            sa.Column("review", sa.Text),
            sa.Column("replacement_id", sa.String(36), sa.ForeignKey("biz_report_version.id")),
            sa.Column("recorded_at", sa.DateTime, nullable=False),
            sa.CheckConstraint("action IN ('ESCALATED','OBJECTED','EXPLAINED','CORRECTED')"),
            sa.CheckConstraint("action <> 'ESCALATED' OR (recipient_id IS NOT NULL AND due_date IS NOT NULL)"),
            sa.CheckConstraint("action <> 'EXPLAINED' OR (clause IS NOT NULL AND review IS NOT NULL)"),
            sa.CheckConstraint("action <> 'CORRECTED' OR replacement_id IS NOT NULL"),
        )
        # Keep the original notice before any future objection reopens an old ticket.
        op.execute("""
            INSERT INTO biz_report_issue_event
                (issue_id, revision, action, actor_id, note, replacement_id, recorded_at)
            SELECT id, revision, 'CORRECTED', resolver_id, resolution, resolved_version_id, resolved_at
            FROM biz_report_issue WHERE status='RESOLVED'
        """)


def downgrade():
    raise RuntimeError("Preserve historical decisions and transfers. Restore a reconciled backup.")
