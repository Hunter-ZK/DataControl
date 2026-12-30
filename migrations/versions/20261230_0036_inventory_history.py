"""Snapshot the currently assigned dictionary once. Never backdate existing rows."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.orm import Session

revision = "20261230_0036"
down_revision = "20261230_0035"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    name = "biz_inventory_point"
    inspector = sa.inspect(bind)
    if not inspector.has_table(name):
        op.create_table(
            name,
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("tenant_id", sa.String(36), nullable=False),
            sa.Column("department_id", sa.String(36), nullable=False),
            sa.Column("dataset_id", sa.String(32), nullable=False),
            sa.Column("revision", sa.Integer(), nullable=False),
            sa.Column("stamp", sa.DateTime(), nullable=False),
            sa.Column("kind", sa.String(16), nullable=False),
            sa.Column("catalog_code", sa.String(64), nullable=False),
            sa.Column("catalog_name", sa.String(64), nullable=False),
            sa.Column("status", sa.String(16), nullable=False),
            sa.Column("table_name", sa.String(180), nullable=False),
            sa.Column("biz_name", sa.String(128), nullable=False),
            sa.Column("field_count", sa.Integer(), nullable=False),
            sa.Column("image", sa.Text(), nullable=False),
            sa.ForeignKeyConstraint(["tenant_id", "department_id"], ["sys_department.tenant_id", "sys_department.id"]),
            sa.UniqueConstraint("tenant_id", "department_id", "dataset_id", "revision"),
            sa.CheckConstraint("revision > 0 AND field_count >= 0"),
            sa.CheckConstraint("kind IN ('baseline','register','assign','change','reverse','move','approve','revoke','gap')"),
        )
        op.create_index("ix_inventory_point_day", name, ["tenant_id", "department_id", "stamp", "dataset_id"])
    else:
        from backend.app.db.inventory_models import InventoryPoint
        columns = {c["name"]: c for c in inspector.get_columns(name)}
        keys = [c["column_names"] for c in inspector.get_unique_constraints(name)]
        if (columns.keys() != set(InventoryPoint.__table__.columns.keys())
                or any(c["nullable"] for c in columns.values())
                or inspector.get_pk_constraint(name)["constrained_columns"] != ["id"]
                or ["tenant_id", "department_id", "dataset_id", "revision"] not in keys):
            raise RuntimeError("Incompatible inventory history. Restore a verified database snapshot.")
    from backend.app.core.inventory_history import baseline
    with Session(bind=bind) as db:
        baseline(db)
        db.commit()


def downgrade():
    raise RuntimeError("Restore a verified backup with the complete change history.")
