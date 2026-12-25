"""Synthetic fixed-form metadata. Only called while preparing a private desktop snapshot."""
from fastapi import HTTPException
from sqlalchemy import select

from backend.app.api import scoped_metrics as api
from backend.app.core import access_policy
from backend.app.db.metric_models import MetricIdentity
from backend.app.db.models import Column
from backend.app.db.report_models import ReportItem, ReportVersion
from backend.app.demo_scenarios import _actors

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
            dict(template, name="绿色贷款占比", code="GREEN_SHARE", kind="COMPOSITE", unit="%",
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
    return {"metrics": len(published)}
