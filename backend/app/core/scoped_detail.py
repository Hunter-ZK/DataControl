"""Project only facts attached to authorized identities. No queries against the legacy global catalog."""
import os

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import aliased

from backend.app.core import access_policy
from backend.app.db.lineage_models import ColumnLineage
from backend.app.db.models import ChangeLog, Column, Dataset, Favorite


def field_links(db, allowed, key):
    src, dst = aliased(Column), aliased(Column)
    a, b = aliased(Dataset), aliased(Dataset)
    edge = ColumnLineage
    rows = db.execute(
        select(edge, src, dst, a, b)
        .join(src, and_(edge.src_column_id == src.asset_id, edge.src_dataset_id == src.dataset_id))
        .join(dst, and_(edge.dst_column_id == dst.asset_id, edge.dst_dataset_id == dst.dataset_id))
        .join(a, a.asset_id == src.dataset_id).join(b, b.asset_id == dst.dataset_id)
        .where(src.dataset_id.in_(allowed), dst.dataset_id.in_(allowed),
               or_(src.dataset_id == key, dst.dataset_id == key)).order_by(edge.id).limit(201))

    def endpoint(table, c):
        return {"id": c.asset_id, "datasetId": table.asset_id, "table": table.table_name, "column": c.column_name}

    return [{"source": endpoint(a, src), "target": endpoint(b, dst),
             "evidence": e.evidence if e.evidence in ("CONFIRMED", "INFERRED") else "UNKNOWN"}
            for e, src, dst, a, b in rows]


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
                         "cnName": c.cn_name, "unit": c.unit, "standardNo": c.standard_no, "codeTableNo": c.code_table_no,
                         "codeValues": [{"value": k, "name": v} for k, v in codes.get(c.code_table_no, ())],
                         "dataType": c.data_type, "description": c.biz_definition, "bizDefinition": c.biz_definition}
                        for c in cols]}
