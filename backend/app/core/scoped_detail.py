"""Project only facts attached to authorized identities. No queries against the legacy global catalog."""
import os

from sqlalchemy import func, select

from backend.app.core import access_policy
from backend.app.core.field_usage import field_usage
from backend.app.core.reference_registry import current_codes
from backend.app.core.scoped_lineage import field_links
from backend.app.core.scoped_events import IMPORT_EVENT, classify, local_time
from backend.app.db.models import ChangeLog, Favorite
from backend.app.db.organization_models import OrganizationAudit


def is_demo(db, row):
    return (access_policy.ENV in {"development", "test"} and os.getenv("DATACONTROL_DESKTOP_FIXTURE") == "1"
            and db.get_bind().dialect.name == "sqlite" and (row.biz_definition or "").startswith("【合成元数据】"))


def usage_for(db, row, cols):
    return field_usage(db, row, cols, is_demo(db, row))


def project(db, actor, row, allowed):
    key = row.asset_id
    demo = is_demo(db, row)
    codes = {}
    if demo:
        from backend.app.demo_detail import CODES
        codes = CODES
    cols = sorted(row.columns, key=lambda c: (c.ordinal_no, c.asset_id))
    codes = current_codes(db, actor, key, codes)
    profile, roles = field_usage(db, row, cols, demo)
    # A declared sample relationship is descriptive only. Never pass it to the
    # join planner, or display it outside this fixture's authorized projection.
    targets = {d["datasetId"] for role in roles.values() for d in role.get("dimensions", []) if d.get("datasetId")}
    if targets:
        from backend.app.db.models import Dataset
        visible = set(db.scalars(select(Dataset.asset_id).where(
            Dataset.asset_id.in_(allowed), Dataset.asset_id.in_(targets))))
        for role in roles.values():
            role["dimensions"] = [d for d in role.get("dimensions", []) if d.get("datasetId") in visible]
    if demo and key == "demo-loan" and profile["state"] == "demo":
        from backend.app.db.models import Dataset, Column
        target = db.scalar(select(Dataset).where(
            Dataset.asset_id.in_(allowed), Dataset.asset_id == "ref-org", Dataset.layer_code == "DIM",
            Dataset.table_name == "DIM_ORG", Dataset.biz_definition.startswith("【合成元数据】"),
            Dataset.columns.any((Column.column_name == "org_id") & (Column.asset_id == "ref-org-0"))))
        for c in cols:
            if target and c.column_name == "org_id" and c.asset_id == "demo-loan-1":
                roles[c.asset_id]["dimensions"] = [dict(datasetId=target.asset_id, table=target.table_name, column="org_id",
                                                       label="演示关联 · 报送机构维表，按同一统计日匹配")]
    links = field_links(db, allowed, key)
    changes = db.scalars(select(ChangeLog).where(ChangeLog.dataset_id == key)
                         .order_by(ChangeLog.change_date.desc(), ChangeLog.id.desc()).limit(51)).all()
    labels = [row.catalog_code, row.layer_code, row.update_freq]
    history = []
    for change in changes[:50]:
        # Never return dictionary snapshots, actors or unscoped free text.
        label = classify(change.change_type, key, change.content)
        msg = {"字典修订": "已应用字典变更，相关引用需复核。", "反向修订": "已登记反向修订。",
               "新增登记": "已登记表元数据。", "描述修订": "已调整表或字段说明。",
               "口径修订": "已调整统计口径。", "字段变更": "已调整字段定义。"}.get(label, "变更类型待核对。")
        if demo and change.change_type == "元数据登记":
            label, msg = "元数据登记", change.content
        history.append({"id": change.id, "changeDate": local_time(change.change_date),
                        "changeType": label or "未归类", "content": msg})
    # The first approved import is recorded in the tenant audit only.
    imported = db.scalar(select(func.min(OrganizationAudit.created_at)).where(
        OrganizationAudit.tenant_id == row.owner_tenant_id, OrganizationAudit.object_id == key,
        OrganizationAudit.action == IMPORT_EVENT))
    if imported:
        history.append({"id": "import", "changeDate": local_time(imported),
                        "changeType": "新增登记", "content": "已通过核准字典首次登记。"})
        history.sort(key=lambda item: item["changeDate"], reverse=True)
    from backend.app.db.models import Catalog
    category = db.get(Catalog, row.catalog_code)
    name = category.catalog_name if category else None
    if demo and name == "地区贷款兼容样例":
        name = "地区贷款"
    return {"catalogName": name, "techOwner": row.tech_owner, "bizOwner": row.biz_owner, "updateFreq": row.update_freq,
            "dataUpdatedAt": row.data_updated_at, "scheduleDesc": row.schedule_desc, "scheduleNode": row.schedule_node,
            "bizDefinition": row.biz_definition, "dataSourceDesc": row.data_source_desc, "grain": row.grain,
            "statCaliber": row.stat_caliber, "usageNotes": row.usage_notes,
            "tags": [{"name": tag, "code": tag} for tag in labels if tag],
            "changes": history[:50], "changesTruncated": len(changes) > 50 or len(history) > 50,
            "fieldLinks": links[:200], "fieldLinksTruncated": len(links) > 200,
            "favorited": db.get(Favorite, (actor.id, "TABLE", key)) is not None,
            "queryProfile": profile,
            "columns": [{**roles.get(c.asset_id, {}), "assetId": c.asset_id, "ordinalNo": c.ordinal_no, "columnName": c.column_name,
                         "isPrimaryKey": c.is_primary_key,
                         "cnName": c.cn_name, "unit": c.unit, "standardNo": c.standard_no, "codeTableNo": c.code_table_no,
                         "codeValues": [{"value": k, "name": v} for k, v in codes.get(c.code_table_no, ())],
                         "dataType": c.data_type, "description": c.biz_definition, "bizDefinition": c.biz_definition}
                        for c in cols]}
