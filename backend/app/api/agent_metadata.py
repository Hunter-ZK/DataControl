"""Read-only organization assistant. All queries use the application metadata store only."""
from datetime import date
import os

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, or_, select
from backend.app.api.scoped_reports import Actor, DB, ID, Limit, Offset
from backend.app.api.scoped_metrics import Assessment, Search, membership
from backend.app.core import access_policy, agent_evidence as evidence, guidance, metric_registry, report_service
from backend.app.core.metric_contract import MetricSpec, assess
from backend.app.db.metric_models import MetricVersion
from backend.app.db.models import Column, Dataset

router = APIRouter(prefix="/api/v1/scoped", tags=["agent-metadata"])


def _query(text):
    evidence.clean(text)
    guidance._validate_question(text)
    return text.strip()


@router.get("/agent/report-items")
def items(period: date, actor: Actor, db: DB, datasetId: ID | None = None, columnId: ID | None = None,
          q: Search = "", offset: Offset = 0, limit: Limit = 30, asOf: str | None = None):
    ticket = evidence.issue(db, actor)
    result = report_service.search(db, actor, period, _query(q), dataset_id=datasetId, column_id=columnId,
                                   department_ids=ticket, limit=limit, offset=offset, as_of=asOf)
    return ticket.deliver(db, actor, result)


@router.get("/guidance/suggest")
def suggest(period: date, actor: Actor, db: DB, q: Search = ""):
    ticket = evidence.issue(db, actor)
    text = _query(q)
    if not text:
        return ticket.deliver(db, actor, {"code": "OK", "data": {"hints": []}})
    # Reuse the same dated search. Published aliases outrank root expansion.
    hits = report_service.search(db, actor, period, text, department_ids=ticket, limit=5)["data"]
    hints = [{"label": "适用表项" if not r["underReview"] else "核定中，暂停引用",
              "detail": f"{r['reportCode']}/{r['itemCode']} · {r['name']} · {r['geography']} v{r['version']}"}
             for r in hits]
    matched = {row["datasetId"] for row in hits if row["datasetId"]}
    by_name = select(Dataset.asset_id).where(
        Dataset.asset_id.in_(ticket.technical),
        or_(Dataset.biz_name.icontains(text, autoescape=True), Dataset.table_name.icontains(text, autoescape=True))
    ).order_by(Dataset.asset_id).limit(5)
    matched.update(db.scalars(by_name))
    hints.extend(evidence.rule_hints(db, ticket, matched))
    # Never join an organization to global dictionaries. Physical names, standard IDs
    # and approved Chinese labels come directly from its classified columns.
    authorized = (select(Column.column_name, Column.cn_name, Column.standard_no, Column.code_table_no)
                  .join(Dataset, Column.dataset_id == Dataset.asset_id)
                  .where(Column.asset_id.in_(ticket.fields), Dataset.asset_id.in_(ticket.technical),
                         Dataset.owner_tenant_id == ticket.tenant, Dataset.status == "ONLINE"))
    fields = authorized.where(or_(func.lower(Column.column_name) == text.casefold(), Column.cn_name == text,
                                  func.lower(Column.standard_no) == text.casefold()))
    for field, label, standard, _ in db.execute(fields.distinct().order_by(Column.column_name).limit(5)):
        hints.append({"label": "字段与标准", "detail": f"{label or field} · {field} · {standard or '待核定'}"})
    fixture = (access_policy.ENV in {"test", "development"} and os.getenv("DATACONTROL_DESKTOP_FIXTURE") == "1"
               and db.get_bind().dialect.name == "sqlite")
    if fixture:
        from backend.app.demo_detail import CODES, AGENT_TERMS
        synthetic = authorized.where(Dataset.biz_definition.startswith("【合成元数据】"))
        names = {field for field, terms in AGENT_TERMS.items() if text.casefold() in terms}
        roots = synthetic.where(Column.column_name.in_(names)).distinct().order_by(Column.column_name).limit(5)
        for field, label, _, _ in db.execute(roots):
            hints.append({"label": "候选词根", "detail": f"{label or field} · {field} · 演示词表 v1，需确认字段角色"})
        # Only the explicitly versioned fixture dictionary supports reverse lookup.
        # No sampled distinct values, profiling results or inferred organization codes.
        for key, pairs in CODES.items():
            matches = [(v, n) for v, n in pairs if text.casefold() in {key.lower(), v.lower(), n.casefold()}]
            if not matches:
                continue
            binding = synthetic.where(Column.code_table_no == key).distinct().order_by(Column.column_name).limit(5)
            for field, label, _, _ in db.execute(binding):
                role = f"{label or field}（{field}）"
                if period.year != 2026:
                    hints.append({"label": "待核对", "detail": f"{key} · {role} 缺少该统计日的有效版本"})
                    continue
                values = "、".join(f"{v} {n}" for v, n in matches)
                hints.append({"label": "演示标准码值", "detail": f"{key} · 2026 版 · {role} · {values}，仅作候选"})
    return ticket.deliver(db, actor, {"code": "OK", "data": {"hints": hints}})


def _assets(ticket):
    return select(Dataset.asset_id, Dataset.biz_name, Dataset.table_name).where(
        Dataset.asset_id.in_(ticket.technical), Dataset.owner_tenant_id == ticket.tenant, Dataset.status == "ONLINE",
        Dataset.asset_id.in_(select(Column.dataset_id).where(Column.asset_id.in_(ticket.fields))))


@router.get("/agent/work-assets")
def assets(actor: Actor, db: DB, period: date | None = None, q: Search = "", offset: Offset = 0, limit: Limit = 50):
    ticket = evidence.issue(db, actor, "task")
    stmt = _assets(ticket)
    term = _query(q)
    if term:
        stmt = stmt.where(or_(Dataset.biz_name.icontains(term, autoescape=True),
                              Dataset.table_name.icontains(term, autoescape=True)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.execute(stmt.order_by(Dataset.biz_name, Dataset.asset_id).offset(offset).limit(limit))
    data = [dict(assetId=key, bizName=name, tableName=table) for key, name, table in rows]
    return ticket.deliver(db, actor, dict(code="OK", data=data, total=total,
                                          nextOffset=offset + limit if offset + limit < total else None))


@router.get("/agent/work-assets/{key}")
def asset(key: ID, actor: Actor, db: DB, period: date | None = None, q: Search = "", offset: Offset = 0,
          limit: Limit = 50, columnId: ID | None = None):
    ticket = evidence.issue(db, actor, "task")
    record = db.execute(_assets(ticket).where(Dataset.asset_id == key)).one_or_none()
    if record is None:
        raise HTTPException(404, "没有可用的授权资料。")
    stmt = select(Column.column_name, Column.cn_name, Column.data_type, Column.asset_id).where(
        Column.dataset_id == key, Column.asset_id.in_(ticket.fields))
    term = _query(q)
    if term:
        stmt = stmt.where(or_(Column.column_name.icontains(term, autoescape=True),
                              Column.cn_name.icontains(term, autoescape=True), Column.asset_id == columnId))
    rows = list(db.execute(stmt.order_by((Column.asset_id == columnId).desc(), Column.is_primary_key.desc(),
                                          Column.ordinal_no).offset(offset).limit(limit + 1)))
    columns = [dict(columnName=f, cnName=n, dataType=t, assetId=i) for f, n, t, i in rows[:limit]]
    return ticket.deliver(db, actor, dict(code="OK", data=dict(
        assetId=key, bizName=record.biz_name, tableName=record.table_name, columns=columns,
        nextOffset=offset + limit if len(rows) > limit else None)))


@router.get("/agent/metrics")
def metrics(period: date, actor: Actor, db: DB, q: Search = "", offset: Offset = 0, limit: Limit = 30,
            topic: Search = "", kind: Search = "", datasetId: ID | None = None, reportVersionId: ID | None = None,
            systemCode: Search = "", frequency: Search = "", timeBehavior: Search = "", hasResult: Search = ""):
    scope = evidence.issue(db, actor, "metric")
    items = metric_registry.project(db, actor, membership(db, actor), period, q=_query(q), limit=limit, offset=offset,
                                    topic=topic, kind=kind, dataset_id=datasetId, report_id=reportVersionId,
                                    system=systemCode, frequency=frequency, behavior=timeBehavior, has_result=hasResult,
                                    agent_scope=scope)
    return scope.deliver(db, actor, items)


def _detail(db, actor, ticket, key, period):
    rows = metric_registry.project(db, actor, membership(db, actor), period, metric_id=key, agent_scope=ticket)["data"]
    if len(rows) != 1:
        raise HTTPException(404, "没有可用的生效口径。")
    return rows[0]


@router.get("/agent/metrics/{key}")
def detail(key: ID, period: date, actor: Actor, db: DB):
    scope = evidence.issue(db, actor, "metric")
    return scope.deliver(db, actor, dict(code="OK", data=_detail(db, actor, scope, key, period)))


@router.post("/agent/metrics/{key}/assess")
def assessment(key: ID, body: Assessment, actor: Actor, db: DB):
    scope = evidence.issue(db, actor, "metric")
    item = _detail(db, actor, scope, key, body.period)
    if item["versionId"] != body.versionId or item["underReview"]:
        metric_registry.conflict("当前口径已变化或正在核定，请刷新。")
    spec = MetricSpec.model_validate_json(db.get(MetricVersion, item["versionId"]).spec)
    data = [r.model_dump(mode="json") | assess(spec, r, body) for r in spec.results]
    return scope.deliver(db, actor, dict(code="OK", data=data))
