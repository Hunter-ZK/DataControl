"""Synthetic fixed-form metadata. Only called while preparing a private desktop snapshot."""
from fastapi import HTTPException
from sqlalchemy import func, select

from backend.app.api import scoped_metrics as api
from backend.app.core import access_policy
from backend.app.db.metric_models import MetricIdentity, MetricVersion
from backend.app.db.models import Column
from backend.app.db.report_models import ReportItem, ReportVersion
from backend.app.demo_scenarios import _actors

SYSTEMS = {
    "存款结构": "存款业务", "信贷结构": "信贷业务", "住房信贷": "信贷业务",
    "绿色金融": "重点领域金融", "普惠小微": "重点领域金融", "信贷风险": "风险管理",
    "跨境结算": "支付结算", "票据融资": "信贷业务", "银行卡": "支付结算",
    "债券估值": "资金业务", "流动性": "风险管理",
}

# Published report, item, canonical name, result grain, dimensions safe to sum, time behavior.
MAPPING = (
    ("G01", "GREEN", "GREEN_BALANCE", ["机构", "绿色分类"], ["机构"], "SNAPSHOT"),
    ("L01", "TOTAL", "LOAN_BALANCE", ["机构"], ["机构"], "SNAPSHOT"),
    ("M02", "END", "DEPOSIT_END", ["机构", "存款类型"], ["机构", "存款类型"], "SNAPSHOT"),
    ("M02", "AVG", "DEPOSIT_AVG", ["机构"], [], "AVERAGE"),
    ("I01", "MICRO", "MICRO_BALANCE", ["客户地区"], ["客户地区"], "SNAPSHOT"),
    ("R01", "PAST_DUE", "OVERDUE_90", ["机构"], ["机构"], "SNAPSHOT"),
    ("R01", "NPL", "NPL_BALANCE", ["机构", "风险等级"], ["机构", "风险等级"], "SNAPSHOT"),
    ("X01", "FLOW", "CROSS_FLOW", ["国别", "收付方向"], ["国别"], "FLOW"),
    ("B01", "DISCOUNT", "BILL_DISCOUNT", ["票据类型"], ["票据类型"], "FLOW"),
    ("H01", "HOME", "HOME_BALANCE", ["客户地区"], ["客户地区"], "SNAPSHOT"),
)


def _publish(db, people, spec, base=None):
    spec = dict(spec, systemCode=SYSTEMS[spec["topic"]])
    draft = api.Draft(departmentId="a1", spec=spec, baseVersionId=base)
    row = api.create(draft, people["author"], db)["data"]
    for action, role in (("submit", "author"), ("approve", "reviewer"), ("publish", "publisher")):
        body = api.Transition(action=action, revision=row["revision"],
                              note="已核对合成表样、行列、结果粒度与引用规则。" if action == "approve" else "")
        row = api.transition(row["versionId"], body, people[role], db)["data"]
    return row["versionId"]


def _base(db, form, key, code, dimensions, additive, behavior):
    source = db.scalar(select(ReportVersion).join(ReportItem, ReportItem.id == ReportVersion.item_id)
                       .where(ReportItem.department_id == "a1", ReportItem.tenant_id == "a",
                              ReportItem.report_code == form, ReportItem.item_code == key,
                              ReportVersion.status == "PUBLISHED", ReportVersion.version == (2 if form == "R01"
                                  and key == "PAST_DUE" else 1)))
    if source is None:
        return
    table = source.dataset_id + "-report"
    field = db.scalar(select(Column).where(Column.dataset_id == table, Column.column_name == source.column_name))
    if not field:
        return
    result = dict(datasetId=table, columnId=field.asset_id, formCode=form, formVersion=source.form_version,
                  position=source.position, itemCode=key, dimensions=dimensions, additiveDimensions=additive,
                  frequency="MONTH", conditions=f"按统计月、机构、表号 {form} 和表项 {key} 取核准批次的{source.position}。")
    results = [result]
    if code == "LOAN_BALANCE":
        # A separate management report reuses the same metric but has only the overall total.
        results.append(dict(result, formCode="GL01", itemCode="LOAN_ALL", position="D03", dimensions=[],
                            additiveDimensions=[], conditions="取内部管理月报全部机构合计行，禁止与分机构结果再次相加。"))
    return dict(code=code, name=source.name, kind="BASE", topic=source.topic, definition=source.definition,
                unit=source.unit, geography=source.geography, timeBehavior=behavior, filters=source.filters,
                nullPolicy=source.null_policy, aggregation=source.aggregation, sourceTitle=source.source_title,
                sourceClause=source.source_clause, validFrom=source.valid_from, results=results)


def seed_metrics(db, *, upgrade=False):
    if access_policy.ENV not in {"test", "development"} or db.get_bind().dialect.name != "sqlite":
        raise RuntimeError("Only available in the private desktop sample")
    if db.scalar(select(MetricIdentity.id).limit(1)):
        raise RuntimeError("Never replace an existing metric library")
    published = {}
    with _actors(db) as people:
        for mapping in MAPPING:
            spec = _base(db, *mapping)
            if spec:
                try:
                    published[spec["code"]] = _publish(db, people, spec)
                except HTTPException:
                    if not upgrade:
                        raise
                    # A user may have withdrawn an item or revoked a grant on the old desktop.
                    db.rollback()
        template = dict(topic="信贷结构", geography="机构所在地", validFrom="2026-01-01",
                        filters="同一月末、机构及折人民币口径，剔除核销项", nullPolicy="缺值先核实，禁止补零",
                        sourceTitle="合成指标编制手册", sourceClause="第三节 · 同范围比较与分母检查")
        extra = [
            dict(template, name="各项贷款余额同比增量", code="LOAN_CHANGE", kind="DERIVED", unit="元",
                 definition="本月末与上年同月末同范围贷款余额之差。", timeBehavior="SNAPSHOT",
                 formula="本期各项贷款余额 − 上年同月末各项贷款余额", dependencies=["LOAN_BALANCE"],
                 aggregation="先核对两个时点的范围和版本，不跨期相加"),
            dict(template, topic="绿色金融", name="绿色贷款占比", code="GREEN_SHARE", kind="COMPOSITE", unit="%",
                 definition="已按主分类去重的绿色贷款余额占同一月末各项贷款余额的比例。", timeBehavior="RATIO",
                 formula="经核定去重的绿色贷款余额 ÷ 各项贷款余额 × 100%，分母为零时不计算",
                 dependencies=["GREEN_BALANCE", "LOAN_BALANCE"], aggregation="先去重，再分别汇总分子和分母后计算"),
        ]
        for spec in extra:
            if all(key in published for key in spec["dependencies"]):
                try:
                    published[spec["code"]] = _publish(db, people, spec)
                except HTTPException:
                    if not upgrade:
                        raise
                    db.rollback()
    return extend_library(db, upgrade=upgrade)


# Synthetic internal forms, kept separate from regulated reports. Each cell is
# tied to an actual field in the isolated ADS directory, never a fabricated value.
INTERNAL = (
    ("loan", "信贷结构", "WRITE_OFF", "当月贷款核销额", "write_off", "FLOW", "机构", "本月核准核销的本金，扣除当月撤销，排除利息"),
    ("micro", "普惠小微", "MICRO_LIMIT", "普惠小微信用额度", "credit_limit", "SNAPSHOT", "企业规模", "按客户合并在用授信额度，含未动用部分"),
    ("card", "银行卡", "CARD_LIMIT", "信用卡共享额度", "shared_limit", "SNAPSHOT", "机构", "同一额度组的主卡与附卡额度仅保留一份"),
    ("card", "银行卡", "CARD_USED", "信用卡已入账用款", "used_amount", "SNAPSHOT", "机构", "仅含实际入账且尚未清偿的共享额度占用，排除冻结款"),
    ("bond", "债券估值", "BOND_FACE", "持仓债券面值", "face_value", "SNAPSHOT", "债券品种", "统计日持仓对应的未到期票面本金，排除代持"),
    ("liquidity", "流动性", "NET_OUT", "30日预计净流出额", "net_outflows", "SNAPSHOT", "机构", "未来三十日预计流出扣减允许抵扣的流入，按同一预测起点计量"),
    ("mortgage", "住房信贷", "HOME_VALUE", "住房抵押物估值", "collateral_value", "SNAPSHOT", "客户地区", "仅纳入在押且评估有效的住房抵押物，多笔贷款按押品去重"),
    ("deposit", "存款结构", "DEP_Q", "季末存款余额", "deposit_balance", "SNAPSHOT", "机构", "最后一日终了尚未支取的存款本金，扣除冻结保证金"),
)

RATIOS = (
    ("信贷风险", "NPL_RATE", "不良贷款率", "NPL_BALANCE", "LOAN_BALANCE", "同日、同机构的次级、可疑及损失类余额占贷款本金的比例"),
    ("信贷风险", "OVERDUE_RATE", "逾期90天及以上贷款占比", "OVERDUE_90", "LOAN_BALANCE", "连续逾期满90天的余额占同期贷款余额的比例，含第90天"),
    ("银行卡", "CARD_RATE", "信用卡额度使用率", "CARD_USED", "CARD_LIMIT", "已入账用款占按额度组去重后的共享额度的比例"),
    ("流动性", "FLOW_COVER", "流动性资产覆盖率", "LIQUID", "NET_OUT", "可用流动性资产对未来三十日净流出的覆盖程度，仅供内部情景分析"),
    ("存款结构", "DEP_RATIO", "月末与日均存款比", "DEPOSIT_END", "DEPOSIT_AVG", "月末存款规模与同月逐日余额平均数的比值"),
)


def _supplement(db):
    for item in (("C01", "ACTIVE", "ACTIVE_CARDS", ["发卡机构"], [], "FLOW"),
                 ("T01", "MARKET", "BOND_MARKET", ["债券品种"], ["债券品种"], "SNAPSHOT"),
                 ("F01", "LIQUID", "LIQUID", ["机构"], ["机构"], "SNAPSHOT")):
        yield _base(db, *item)
    common = dict(validFrom="2026-01-01", geography="机构所在地", nullPolicy="未报或缺失单独列示，复核前不得填零",
                  sourceTitle="内部固定表样说明（合成）")
    for i, (domain, topic, code, name, column, behavior, dim, rule) in enumerate(INTERNAL, 1):
        quarter = code == "DEP_Q"
        table = f"demo-{domain}-" + ("quarterly" if quarter else "report")
        field = db.scalar(select(Column).filter_by(dataset_id=table, column_name=column))
        if field is None:
            continue
        form = "IQ01" if quarter else "IM01"
        cell = dict(datasetId=table, columnId=field.asset_id, formCode=form, itemCode=code,
                    formVersion="2026.1", position=f"C{i:02}", frequency="QUARTER" if quarter else "MONTH",
                    dimensions=[dim], additiveDimensions=[dim] if code not in ("CARD_LIMIT", "HOME_VALUE") else [],
                    conditions=f"取{form}中{code}的最终核准批次，按{dim}定位，剔除合计行。")
        yield dict(common, name=name, code=code, topic=topic, kind="BASE", unit="元", timeBehavior=behavior,
                   geography="客户所在地" if dim == "客户地区" else "机构所在地",
                   definition=rule + "。", filters="仅限本期有效记录，折人民币计量",
                   aggregation="仅累加无重叠期间的核销额" if behavior == "FLOW" else "时点数禁止跨期加总，先核对去重范围",
                   sourceClause=f"{form} · {cell['position']} · {rule}。", results=[cell])
    for topic, code, name, top, bottom, rule in RATIOS:
        yield dict(common, name=name, code=code, topic=topic, kind="COMPOSITE", unit="%", timeBehavior="RATIO",
                   definition=rule + "。", filters="期间、机构、币种一致，分母小于或等于零时不计算",
                   aggregation="按相同范围分别汇总分子、分母后重算，禁止直接相加或平均",
                   formula=f"{top} ÷ {bottom} × 100%", dependencies=[top, bottom], sourceClause=f"比例指标附表 · {rule}。")


def extend_library(db, *, upgrade=True):
    if access_policy.ENV not in {"test", "development"} or db.get_bind().dialect.name != "sqlite":
        raise RuntimeError("Only available in the private desktop sample")
    scope = select(MetricIdentity).filter_by(tenant_id="a", department_id="a1")
    existing = {m.code: m.id for m in db.scalars(scope)}
    if upgrade:
        # Only classify the original approved fixtures. Never replace edits, later versions or custom entries.
        for code in [m[2] for m in MAPPING] + ["LOAN_CHANGE", "GREEN_SHARE"]:
            if code in existing:
                original = db.scalar(select(MetricVersion).filter_by(metric_id=existing[code], version=1))
                if original and original.system_code == "未分类" and original.topic in SYSTEMS:
                    # Earlier kits filed the green share under 信贷结构. Preserve its signed topic.
                    original.system_code = SYSTEMS["绿色金融" if code == "GREEN_SHARE" else original.topic]
        db.commit()
    with _actors(db) as people:
        for spec in _supplement(db):
            if spec is None or spec["code"] in existing:
                continue
            try:
                first = _publish(db, people, spec)
                if spec["code"] == "DEP_Q":
                    _publish(db, people, dict(spec, validFrom="2026-10-01", filters="剔除冻结保证金及待清算户",
                                             definition="季末存款本金扣除冻结保证金和待清算户余额。",
                                             sourceClause="IQ01 · 第2版 · 补充待清算户排除规则。"), first)
            except HTTPException:
                if not upgrade:
                    raise
                db.rollback()
    return {"metrics": db.scalar(select(func.count()).select_from(scope.subquery()))}
