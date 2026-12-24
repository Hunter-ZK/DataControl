"""Descriptive metadata for the isolated desktop corpus. No live scheduler or business rows."""
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from backend.app.core import access_policy
from backend.app.db.lineage_models import ColumnLineage
from backend.app.db.models import ChangeLog, Dataset, TableLineage

CODES = {
    "DC-CURRENCY": (("CNY", "人民币"), ("USD", "美元"), ("EUR", "欧元")),
    "DC-AREA": (("A01", "演练东区"), ("A02", "演练西区"), ("A99", "待核定地区")),
    "DC-CHECK": (("P", "待核验"), ("Y", "已确认"), ("N", "待更正")),
}


def enrich(db):
    if access_policy.ENV not in {"test", "development"} or db.get_bind().dialect.name != "sqlite":
        raise RuntimeError("Only available for synthetic desktop profiles")
    from backend.app.demo_directory import TOPICS
    rules = {topic.code: topic.rule for topic in TOPICS}
    tables = {row.asset_id: row for row in db.scalars(select(Dataset).options(selectinload(Dataset.columns)))
              if row.asset_id.startswith(("demo-", "visible-", "hidden-")) and
              (row.biz_definition or "").startswith("【合成元数据】")}
    if len(tables) != 204:
        raise RuntimeError("样本结构与已知版本不符，原样本未改动。")
    for key, table in tables.items():
        monthly = key.endswith(("-check", "-report")) or table.table_name.endswith("_MONTHLY")
        table.update_freq = "季末" if key.endswith("-quarterly") else "月末" if monthly else "每日"
        table.schedule_desc = f"{table.update_freq}结账后次日 07:00，先核验上游批次，再发布元数据快照。"
        table.schedule_node = "sample." + key
        table.tech_owner, table.biz_owner = "数仓维护岗", "统计报送岗"
        table.data_source_desc = "合成报送资料 · " + (table.catalog_code or "地区统计")
        table.usage_notes = "核对统计日、地区划分与计量单位。金额字段的存储单位与报送单位可能不同。"
        table.stat_caliber = rules.get(table.catalog_code, "按报表与统计日区分机构所在地和客户所在地，禁止混用。")
        table.data_updated_at = datetime(2026, 12, 1, 7)
        db.add(ChangeLog(dataset_id=key, change_date=datetime(2026, 12, 1, 7), change_type="元数据登记",
                         content="已登记字段定义、更新频率与合成资料来源。", changed_by="合成目录维护岗"))
        for n, c in enumerate(sorted(table.columns, key=lambda x: x.ordinal_no), 1):
            c.ordinal_no = n
            c.standard_no = "DC-" + c.column_name.replace("%", "_PCT_").upper()
            if c.column_name.endswith("region"):
                c.code_table_no = "DC-AREA"
            elif c.column_name == "currency":
                c.code_table_no = "DC-CURRENCY"
            elif c.column_name == "check_state":
                c.code_table_no = "DC-CHECK"
    # Only the following identifiers have a defined pass-through contract in this fixture.
    for link in db.scalars(select(TableLineage).where(TableLineage.evidence == "CONFIRMED")):
        a, b = tables.get(link.src_asset_id), tables.get(link.dst_asset_id)
        if not a or not b or a.catalog_code != b.catalog_code:
            continue
        for name in ("stat_date", "org_id", "currency"):
            src = next((c for c in a.columns if c.column_name == name), None)
            dst = next((c for c in b.columns if c.column_name == name), None)
            if src and dst:
                db.add(ColumnLineage(src_dataset_id=a.asset_id, dst_dataset_id=b.asset_id,
                                     src_column_id=src.asset_id, dst_column_id=dst.asset_id,
                                     task_name="demo.direct", evidence="CONFIRMED", relation_type="DIRECT"))
    db.flush()
