"""Two approved reuse decisions and one independent review for a fresh synthetic sample."""
from uuid import uuid4

from sqlalchemy import select

from backend.app.api import metric_cases as api, scoped_metrics
from backend.app.core import access_policy
from backend.app.db.metric_case_models import MetricCase
from backend.app.demo_scenarios import SEP, _actors


def seed_demo(db):
    if access_policy.ENV not in {"test", "development"} or db.get_bind().dialect.name != "sqlite":
        raise RuntimeError("Only available in the private desktop sample")
    if db.scalar(select(MetricCase.id).limit(1)):
        raise RuntimeError("Only seed cases on a fresh sample")
    with _actors(db) as people:
        reader = people["reader"]
        metrics = {x["code"]: x for x in scoped_metrics.browse(SEP, reader, db, limit=100)["data"]}

        def case(code, title, scope, rationale, dimensions, excluded, approve=True):
            m = metrics[code]
            fixed = m["results"][0]
            payload = api.Submission(
                requestKey=uuid4(), title=title, scope=scope, rationale=rationale,
                target=dict(period=SEP, frequency=fixed["frequency"], timeBehavior=m["timeBehavior"],
                            dimensions=dimensions, unit=m["unit"], geography=m["geography"]),
                selected=dict(id=m["id"], versionId=m["versionId"],
                              **{k: fixed[k] for k in ("formCode", "formVersion", "position", "itemCode",
                                                       "datasetId", "columnId")}),
                excluded=[dict(id=metrics[k]["id"], versionId=metrics[k]["versionId"], reason=reason)
                          for k, reason in excluded.items()])
            result = api.submit(payload, reader, db)["data"]
            if approve:
                body = api.Decision(action="approve", revision=result["revision"],
                                    note="已核对统计范围、报告频度与固定表样位置，仅限同口径的合成演练。")
                api.decide(result["id"], "a1", body, people["reviewer"], db)

        case("DEPOSIT_END", "按机构核对月末存款余额", "仅统计月末在账存款，剔除冻结保证金，按机构所在地归属。",
             "保留机构，沿存款类型汇总，排除合计行且不跨月累加。", ["机构"],
             {"DEPOSIT_AVG": "日均值无法替代月末时点余额。", "DEP_Q": "季度表不覆盖每个月末。"})
        case("LOAN_BALANCE", "按机构核对月末各项贷款", "按机构所在地列示同月末贷款，不重复汇总合计行。",
             "使用各项贷款的机构粒度，内部合计报表不能反推机构。", ["机构"], {})
        case("DEPOSIT_END", "按机构和存款类型列示月末余额", "按机构所在地分组，保留各存款类型，排除冻结保证金。",
             "直接使用月报原粒度，逐机构逐类型核对。", ["机构", "存款类型"],
             {"DEPOSIT_AVG": "自然月日均口径无法代替月末余额。"}, approve=False)
