"""Descriptive metadata for the isolated desktop corpus. No live scheduler or business rows."""
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from backend.app.core import access_policy
from backend.app.db.lineage_models import ColumnLineage
from backend.app.db.models import ChangeLog, Dataset, TableLineage

# Approved synonyms for the 2026 desktop fixture. Distinct business roles
# intentionally have no shared default. Evidence selection always requires a binding.
AGENT_TERMS = {
    "currency": ("币种", "货币", "币别", "ccy"),
    "stat_date": ("统计日", "统计日期", "统计时点", "as of date"),
    "org_region": ("机构所在地", "报送机构所在地"),
    "client_region": ("客户所在地", "客户地区"),
    "green_balance": ("绿贷余额", "绿色贷款余额", "green loan balance"),
}

CODES = {
    "DC-TERM": (("S", "短期"), ("M", "中期"), ("L", "长期")),
    "DC-CURRENCY": (("CNY", "人民币"), ("USD", "美元"), ("EUR", "欧元")),
    "DC-AREA": (("A01", "演练东区"), ("A02", "演练西区"), ("A99", "待核定地区")),
    "DC-CHECK": (("P", "待核验"), ("Y", "已确认"), ("N", "待更正")),
}


# Explicit contracts of this isolated corpus only. The clean tables lack a source
# record identifier, and card aggregates lack the shared-credit group identifier.
# Leave their primary keys unregistered instead of asserting incomplete keys.
# topic -> (aggregate dimensions, amount checked against the submitted result)
_TOPIC_KEYS = {
    "deposit": (("deposit_type",), "deposit_balance"),
    "green": (("green_class", "taxonomy_version"), "green_balance"),
    "micro": (("size_class", "credit_limit"), "micro_balance"),
    "overdue": (("overdue_days", "due_date"), "overdue_balance"),
    "risk": (("risk_level",), "npl_balance"),
    "cross": (("country", "direction"), "settled_amount"),
    "loan": (("loan_type",), "loan_balance"),
    "bill": (("bill_type", "maturity_date"), "discount_amount"),
    "card": (None, "used_amount"),
    "bond": (("bond_type",), "market_value"),
    "liquidity": (("horizon_days",), "liquid_assets"),
    "mortgage": (("ltv_ratio",), "mortgage_balance"),
}


# Secondary fixed-form measures explicitly routed to the ADS reporting table.
_REPORT_FIELDS = {
    "loan": ("write_off",), "micro": ("credit_limit",), "card": ("shared_limit", "active_count"),
    "bond": ("face_value",), "liquidity": ("net_outflows",), "mortgage": ("collateral_value",),
}


def _tables(db, *, legacy_checks=False):
    if access_policy.ENV not in {"test", "development"} or db.get_bind().dialect.name != "sqlite":
        raise RuntimeError("Only available for synthetic desktop profiles")
    tables = {row.asset_id: row for row in db.scalars(select(Dataset).options(selectinload(Dataset.columns)))
              if row.asset_id.startswith(("demo-", "visible-", "hidden-")) and
              (row.biz_definition or "").startswith("【合成元数据】")}
    from backend.app.demo_directory import COMMON, TOPICS, VARIANTS, _regional

    # A reserved prefix alone is not proof of identity. Require the exact
    # workspace, owner, physical names and stable column IDs of the fixture.
    def identity(table):
        return (table.owner_tenant_id, table.workspace_code, table.table_name,
                {c.asset_id: c.column_name for c in table.columns})

    expected = {table.asset_id: identity(table) for table, _ in _regional()}
    for topic in TOPICS:
        for variant, layer, _, _, extra in VARIANTS:
            key = "demo-" + topic.code + ("" if variant == "monthly" else "-" + variant)
            names = {f"{key}-{i}": f.name for i, f in enumerate(COMMON + topic.fields + extra)}
            # Older verified desktop editions lack both of the new optional sample fields.
            if key == "demo-loan" and key in tables and len(tables[key].columns) == len(names) + 2:
                for name in ("loan_term_band", "pt_month"):
                    names[f"{key}-{len(names)}"] = name
            if key == "demo-loan-clean" and key in tables and len(tables[key].columns) == len(names) + 2:
                for name in ("customer_id", "loan_rate"):
                    names[f"{key}-{len(names)}"] = name
            if legacy_checks and variant == "check":
                layer = "DQC"
            expected[key] = ("a", "s", f"{layer}_{topic.code.upper()}_{variant.upper()}", names)
    if {key: identity(table) for key, table in tables.items()} != expected:
        raise RuntimeError("样本结构与已知版本不符，原样本未改动。")
    return tables


def upgrade_catalog_layers(db, initial):
    """Run once in an isolated, verified copy. Never relabel imported tables."""
    from backend.app.core.inventory_history import record
    from backend.app.demo_directory import add_org_dimension
    legacy = db.get(Dataset, "demo-loan-check").table_name == "DQC_LOAN_CHECK"
    rows = _tables(db, legacy_checks=legacy)
    changed = []
    if legacy:
        for key, row in rows.items():
            if key.endswith("-check"):
                if row.layer_code != "DQC":
                    raise RuntimeError("演示复核表分层已修改，停止升级。")
                row.layer_code = "OLVER"
                row.table_name = row.table_name.replace("DQC_", "OLVER_", 1)
                changed.append(key)
        record(db, changed, "change")
    if db.get(Dataset, "ref-org") is None:
        initial["fields"] += add_org_dimension(db)
        initial["datasets"] += 1
        initial["readerDatasets"] += 1
        record(db, ["ref-org"], "register")


def upgrade_loan_examples(db):
    """Only extend verified synthetic tables in a staged copy. Keep grants and custom definitions intact."""
    from backend.app.core.inventory_history import record
    from backend.app.db.models import Column
    from backend.app.demo_directory import LOAN_MEASURES

    tables = _tables(db)
    clean = tables["demo-loan-clean"]
    added = 0
    changed = set()
    if not any(c.column_name == "loan_rate" for c in clean.columns):
        for field in LOAN_MEASURES:
            index = len(clean.columns)
            clean.columns.append(Column(asset_id=f"{clean.asset_id}-{index}", ordinal_no=index + 1,
                                        column_name=field.name, cn_name=field.title, data_type=field.dtype,
                                        unit=field.unit, biz_definition=field.meaning))
            added += 1
        changed.add(clean.asset_id)
    for c in tables["demo-loan"].columns:
        if c.column_name == "loan_term_band" and not c.code_table_no:
            c.code_table_no = "DC-TERM"
            changed.add(c.dataset_id)
    if changed:
        record(db, changed, "change")
    return added


def seed_lineage(db):
    """Upgrade a private desktop copy without rewriting change history or existing facts."""
    tables = _tables(db)
    _seed_lineage(db, tables)


def _seed_lineage(db, tables):
    keys = {f"{'visible' if i < 100 else 'hidden'}-{i:03}": ("stat_date", "org_id", "region", "currency")
            for i in range(120)}
    confirmed = set(db.execute(select(TableLineage.src_asset_id, TableLineage.dst_asset_id)
                               .where(TableLineage.evidence == "CONFIRMED")))
    existing = set(db.execute(select(ColumnLineage.src_column_id, ColumnLineage.dst_column_id)))
    columns = {k: {f.column_name: f for f in t.columns} for k, t in tables.items()}

    def register(source, target, name, output=None, *, derived=False):
        if (source, target) not in confirmed:
            return
        src = columns[source][name].asset_id
        dst = columns[target][output or name].asset_id
        if (src, dst) in existing:
            return
        existing.add((src, dst))
        db.add(ColumnLineage(src_dataset_id=source, dst_dataset_id=target,
                             src_column_id=src, dst_column_id=dst,
                             task_name="demo.derived" if derived else "demo.direct",
                             evidence="CONFIRMED", relation_type="DERIVED" if derived else "DIRECT"))

    for topic, (dims, amount) in _TOPIC_KEYS.items():
        monthly = "demo-" + topic
        raw, clean, daily, report, quarterly, check = (
            monthly + "-" + v for v in ("raw", "clean", "daily", "report", "quarterly", "check"))
        keys[raw] = ("batch_no", "line_no")
        keys[clean] = None
        keys[daily] = keys[monthly] = keys[quarterly] = (
            ("stat_date", "org_id", "client_region", "currency", *dims) if dims else None)
        if monthly == "demo-loan" and "loan_term_band" in columns[monthly]:
            keys[monthly] = (*keys[monthly], "loan_term_band")
        keys[report] = ("stat_date", "org_id", "form_code", "item_code")
        keys[check] = ("stat_date", "org_id", "check_code")
        # Only declared source pairs in the same sample topic qualify. The
        # inferred quarterly link does not have any validated field mappings.
        for src, dst in ((raw, clean), (clean, daily), (daily, monthly),
                         (monthly, report), (monthly, check), (report, check)):
            for name in ("stat_date", "org_id", "currency"):
                register(src, dst, name)
            if dst == check:
                register(src, dst, amount, "delta_cny", derived=True)
            else:
                for measure in (amount, *_REPORT_FIELDS.get(topic, ())):
                    register(src, dst, measure, derived=src != raw)
                if dst != report:
                    for name in ("client_region", *(dims or ())):
                        register(src, dst, name)
    register("demo-deposit-daily", "demo-deposit", "deposit_balance", "daily_avg", derived=True)
    register("demo-deposit", "demo-deposit-report", "daily_avg", derived=True)
    register("visible-000", "demo-loan", "loan_balance", derived=True)
    if tables.keys() != keys.keys():
        raise RuntimeError("合成表的标识与已知版本不符，停止升级。")
    for key, names in keys.items():
        if names is None:
            continue
        if not set(names).issubset(columns[key]):
            raise RuntimeError("合成表的主键字段不完整，停止升级。")
        for field in columns[key].values():
            if field.is_primary_key is None:
                field.is_primary_key = field.column_name in names
    db.flush()


def enrich(db):
    from backend.app.demo_directory import TOPICS
    rules = {topic.code: topic.rule for topic in TOPICS}
    tables = _tables(db)
    for i, (key, table) in enumerate(sorted(tables.items())):
        monthly = key.endswith(("-check", "-report")) or table.table_name.endswith("_MONTHLY")
        table.update_freq = "季末" if key.endswith("-quarterly") else "月末" if monthly else "每日"
        table.schedule_desc = f"{table.update_freq}结账后次日 07:00，先核验上游批次，再发布元数据快照。"
        table.schedule_node = "sample." + key
        table.tech_owner, table.biz_owner = "数仓维护岗", "统计报送岗"
        table.data_source_desc = "合成报送资料 · " + (table.catalog_code or "地区统计")
        table.usage_notes = "核对统计日、地区划分与计量单位。金额字段的存储单位与报送单位可能不同。"
        table.stat_caliber = rules.get(table.catalog_code, "按报表与统计日区分机构所在地和客户所在地，禁止混用。")
        table.data_updated_at = datetime(2026, 12, 1, 7)
        # Fixed, synthetic metadata events for management drills. No edits to previous samples.
        registration = datetime(2026, 12 if i % 6 == 0 else 11, 1 + i % 17, 7)
        db.add(ChangeLog(dataset_id=key, change_date=registration, change_type="元数据登记",
                         content="已登记字段定义、更新频率与合成资料来源。", changed_by="合成目录维护岗"))
        if i % 5 == 0 or key == "demo-green":
            db.add(ChangeLog(dataset_id=key, change_date=datetime(2026, 12, 18 + i % 9, 3),
                             change_type="CALIBER", content="合成演练 · 口径修订", changed_by="合成目录维护岗"))
        if i % 13 == 0 or key == "demo-green":
            db.add(ChangeLog(dataset_id=key, change_date=datetime(2026, 12, 27 + i % 3, 5),
                             change_type="DESCRIPTION", content="合成演练 · 补充说明", changed_by="合成目录维护岗"))
        for n, c in enumerate(sorted(table.columns, key=lambda x: x.ordinal_no), 1):
            c.ordinal_no = n
            c.standard_no = "DC-" + c.column_name.replace("%", "_PCT_").upper()
            if c.column_name.endswith("region"):
                c.code_table_no = "DC-AREA"
            elif c.column_name == "loan_term_band":
                c.code_table_no = "DC-TERM"
            elif c.column_name == "currency":
                c.code_table_no = "DC-CURRENCY"
            elif c.column_name == "check_state":
                c.code_table_no = "DC-CHECK"
    _seed_lineage(db, tables)
