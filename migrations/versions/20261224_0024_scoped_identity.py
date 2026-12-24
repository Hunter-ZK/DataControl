"""Preserve asset IDs, qualify physical names and fence scoped knowledge."""
from alembic import op
import sqlalchemy as sa

revision = "20261224_0024"
down_revision = "20261210_0023"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("ast_dataset"):
        if bind.dialect.name == "sqlite":
            # Very early partial fixtures (0008) contain no asset catalog.
            return
        raise RuntimeError("Missing asset catalog")
    if "owner_tenant_id" not in {c["name"] for c in inspector.get_columns("ast_dataset")}:
        op.add_column("ast_dataset", sa.Column("owner_tenant_id", sa.String(36)))
    if bind.scalar(sa.text("""
        SELECT 1 FROM sys_asset_scope s LEFT JOIN ast_dataset d ON d.asset_id = s.dataset_id
        LEFT JOIN sys_department p ON p.id = s.department_id AND p.tenant_id = s.tenant_id
        WHERE d.asset_id IS NULL OR p.id IS NULL OR d.owner_tenant_id <> s.tenant_id LIMIT 1
    """)):
        raise RuntimeError("Unresolved dataset ownership. Reconcile before upgrading")
    if bind.scalar(sa.text("""
        SELECT 1 FROM biz_scoped_knowledge_rule r LEFT JOIN sys_asset_scope s
        ON s.dataset_id = r.dataset_id AND s.tenant_id = r.tenant_id AND s.department_id = r.department_id
        WHERE s.dataset_id IS NULL LIMIT 1
    """)):
        raise RuntimeError("Unresolved rule ownership. Reconcile before upgrading")
    op.execute("""
        UPDATE ast_dataset SET owner_tenant_id =
          (SELECT s.tenant_id FROM sys_asset_scope s WHERE s.dataset_id = ast_dataset.asset_id)
        WHERE owner_tenant_id IS NULL AND asset_id IN (SELECT dataset_id FROM sys_asset_scope)
    """)
    # Revision 0001 uses live ORM metadata, so empty installations may already
    # have these indexes. Build new uniqueness before removing the old one.
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_dataset_owner_name "
               "ON ast_dataset(owner_tenant_id, workspace_code, table_name)")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_dataset_unassigned_name "
               "ON ast_dataset(table_name) WHERE owner_tenant_id IS NULL")
    for index in inspector.get_indexes("ast_dataset"):
        if index["name"] == "ix_ast_dataset_table_name" and index["unique"]:
            op.drop_index(index["name"], table_name="ast_dataset")
    op.execute("CREATE INDEX IF NOT EXISTS ix_ast_dataset_table_name ON ast_dataset(table_name)")
    if bind.dialect.name == "postgresql":
        op.create_foreign_key("fk_dataset_owner", "ast_dataset", "sys_tenant",
                              ["owner_tenant_id"], ["id"])
        op.create_unique_constraint("uq_dataset_identity", "ast_dataset", ["asset_id", "owner_tenant_id"])
        op.create_foreign_key("fk_scope_dataset_owner", "sys_asset_scope", "ast_dataset",
                              ["dataset_id", "tenant_id"], ["asset_id", "owner_tenant_id"])
        keys = ["dataset_id", "tenant_id", "department_id"]
        op.create_unique_constraint("uq_scope_identity", "sys_asset_scope", keys)
        op.create_foreign_key("fk_rule_asset_scope", "biz_scoped_knowledge_rule", "sys_asset_scope", keys, keys)
    # An upgraded AGENT account never inherits sandbox execution. No role
    # binding is added by this migration. Never repurpose a custom role.
    if bind.scalar(sa.text("SELECT 1 FROM sys_scoped_role WHERE code = 'SQL_TESTER' "
                           "AND kind <> 'BUILTIN' LIMIT 1")):
        raise RuntimeError("Rename the custom SQL_TESTER role before migration")
    op.execute("DELETE FROM sys_scoped_role_permission WHERE role_code = 'AGENT' "
               "AND permission = 'sql:test' AND tenant_id IN "
               "(SELECT tenant_id FROM sys_scoped_role WHERE code = 'AGENT' AND kind = 'BUILTIN')")
    op.execute("INSERT INTO sys_scoped_role(tenant_id, code, name, kind) "
               "SELECT id, 'SQL_TESTER', '合成测试员', 'BUILTIN' FROM sys_tenant WHERE 1=1 "
               "ON CONFLICT (tenant_id,code) DO NOTHING")
    op.execute("INSERT INTO sys_scoped_role_permission(tenant_id,role_code,permission) "
               "SELECT id, 'SQL_TESTER', 'sql:test' FROM sys_tenant WHERE 1=1 "
               "ON CONFLICT (tenant_id,role_code,permission) DO NOTHING")
    for table in ("sys_asset_scope", "biz_scoped_knowledge_rule"):
        if bind.dialect.name == "postgresql":
            op.execute(f"CREATE TRIGGER dc_epoch_{table} AFTER INSERT OR UPDATE OR DELETE OR TRUNCATE "
                       f"ON {table} FOR EACH STATEMENT EXECUTE FUNCTION dc_bump_epoch()")
        else:
            for event in ("INSERT", "UPDATE", "DELETE"):
                op.execute(f"CREATE TRIGGER IF NOT EXISTS dc_epoch_{table}_{event.lower()} "
                           f"AFTER {event} ON {table} BEGIN UPDATE sys_knowledge_epoch "
                           "SET revision = revision + 1 WHERE id = 1; END")


def downgrade():
    raise RuntimeError("Names may now overlap across tenants. Restore a reconciled backup instead")
