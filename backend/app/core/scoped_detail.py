"""Project only facts attached to authorized identities. No queries against the legacy global catalog."""
import os

from sqlalchemy import select

from backend.app.core import access_policy
from backend.app.core.scoped_lineage import field_links
from backend.app.db.models import ChangeLog, Favorite


def project(db, actor, row, allowed):
    key = row.asset_id
    demo = (access_policy.ENV in {"development", "test"} and os.getenv("DATACONTROL_DESKTOP_FIXTURE") == "1"
            and db.get_bind().dialect.name == "sqlite" and (row.biz_definition or "").startswith("【合成元数据】"))
    codes = {}
    if demo:
        from backend.app.demo_detail import CODES
        codes = CODES
    cols = sorted(row.columns, key=lambda c: (c.ordinal_no, c.asset_id))
    links = field_links(db, allowed, key)
    changes = db.scalars(select(ChangeLog).where(ChangeLog.dataset_id == key)
                         .order_by(ChangeLog.change_date.desc(), ChangeLog.id.desc()).limit(51)).all()
    labels = [row.catalog_code, row.layer_code, row.update_freq]
    history = []
    for change in changes[:50]:
        # Never return dictionary snapshots, approval payloads or unscoped free text.
        msg = {"DICT_CHANGE": "已应用字典变更，相关引用需复核。", "DICT_REVERSE": "已登记反向修订。"}.get(change.change_type)
        if msg is None:
            msg = change.content if demo and change.change_type == "元数据登记" else "已更新表元数据。"
        history.append({"id": change.id, "changeDate": change.change_date,
                        "changeType": change.change_type, "content": msg})
    return {"techOwner": row.tech_owner, "bizOwner": row.biz_owner, "updateFreq": row.update_freq,
            "dataUpdatedAt": row.data_updated_at, "scheduleDesc": row.schedule_desc, "scheduleNode": row.schedule_node,
            "bizDefinition": row.biz_definition, "dataSourceDesc": row.data_source_desc, "grain": row.grain,
            "statCaliber": row.stat_caliber, "usageNotes": row.usage_notes,
            "tags": [{"name": tag, "code": tag} for tag in labels if tag],
            "changes": history, "changesTruncated": len(changes) > 50,
            "fieldLinks": links[:200], "fieldLinksTruncated": len(links) > 200,
            "favorited": db.get(Favorite, (actor.id, "TABLE", key)) is not None,
            "columns": [{"assetId": c.asset_id, "ordinalNo": c.ordinal_no, "columnName": c.column_name,
                         "isPrimaryKey": c.is_primary_key,
                         "cnName": c.cn_name, "unit": c.unit, "standardNo": c.standard_no, "codeTableNo": c.code_table_no,
                         "codeValues": [{"value": k, "name": v} for k, v in codes.get(c.code_table_no, ())],
                         "dataType": c.data_type, "description": c.biz_definition, "bizDefinition": c.biz_definition}
                        for c in cols]}
