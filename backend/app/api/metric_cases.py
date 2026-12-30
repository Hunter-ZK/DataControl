"""Reviewed, department-scoped choices of a fixed metric result. No underlying business values."""
from collections import defaultdict
from datetime import date
import json
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field, model_validator
from sqlalchemy import or_, select

from backend.app.api.organization import audit, commit
from backend.app.api.scoped_knowledge import check_action, envelope, membership
from backend.app.api.scoped_metrics import enabled
from backend.app.api.scoped_reports import Actor, DB, ID, Input, Offset, Revision
from backend.app.core import agent_evidence, metric_registry, scoped_permissions
from backend.app.core.clock import utc_now
from backend.app.core.metric_contract import Code, MetricSpec, ReuseNeed, assess
from backend.app.db.metric_case_models import MetricCase as Case
from backend.app.db.metric_models import MetricIdentity, MetricVersion

router = APIRouter(prefix="/api/v1/scoped/metric-cases", tags=["metric-cases"], dependencies=[Depends(enabled)])
admin_router = APIRouter(prefix="/api/v1/admin/organization/metric-cases", tags=["metric-case-review"],
                         dependencies=[Depends(enabled)])
Limit = Annotated[int, Query(ge=1, le=20)]
Search = Annotated[str, Query(max_length=120)]
Status = Literal["PENDING", "APPROVED", "RETURNED", "RETIRED"]


class Target(ReuseNeed):
    timeBehavior: Literal["SNAPSHOT", "FLOW", "RATIO", "AVERAGE"]


class Candidate(Input):
    id: ID
    versionId: ID


class Exclusion(Candidate):
    reason: str = Field(min_length=4, max_length=400)


class Choice(Candidate):
    formCode: Code
    itemCode: Code
    position: str = Field(pattern=r"^[A-Z]{1,4}[0-9]{1,7}$")
    formVersion: str = Field(min_length=1, max_length=64)
    datasetId: str = Field(min_length=1, max_length=32)
    columnId: str = Field(min_length=1, max_length=40)


class Submission(Input):
    requestKey: UUID
    title: str = Field(min_length=4, max_length=120)
    scope: str = Field(min_length=6, max_length=800)
    rationale: str = Field(min_length=6, max_length=800)
    target: Target
    selected: Choice
    excluded: list[Exclusion] = Field(max_length=2)
    sourceId: ID | None = None

    @model_validator(mode="after")
    def distinct(self):
        if len({candidate.id for candidate in self.candidates}) != len(self.candidates):
            raise ValueError("选用和排除的指标不能重复")
        return self

    @property
    def candidates(self):
        return [self.selected, *self.excluded]


class Decision(Input):
    action: Literal["approve", "return", "retire"]
    revision: Revision
    note: str = Field(min_length=6, max_length=800)


def _visible(actor, member, *, department=None, mine=False):
    # Approval is only visible inside the original department. An unreviewed
    # proposal can be read by its creator and the department's reviewers only.
    allowed = scoped_permissions.readable_departments(actor.id, member.tenant_id)
    stmt = (select(Case).where(Case.tenant_id == member.tenant_id, Case.department_id.in_(allowed))
            .execution_options(populate_existing=True))
    if department is not None:
        return stmt.where(Case.department_id == department)
    if mine is None:
        return stmt.where(or_(Case.author_id == actor.id, Case.status == "APPROVED"))
    if mine:
        return stmt.where(Case.author_id == actor.id)
    return stmt.where(Case.status == "APPROVED")


def _one(db, actor, member, key, department=None):
    stmt = _visible(actor, member, department=department, mine=None)
    row = db.scalar(stmt.where(Case.id == key).execution_options(populate_existing=True))
    if not row:
        raise HTTPException(404, "案例不存在或已无权查看。")
    return row


def _metrics(db, actor, tenant, day, ids):
    # Hydrate all candidates for a given date in a single batch, using exactly
    # the portal's dated report checks, approved version window and dependency graph.
    allowed = scoped_permissions.readable_departments(actor.id, tenant)
    rows = list(db.execute(metric_registry._rows(tenant, allowed, day).where(MetricIdentity.id.in_(ids))))
    return {m["id"]: m for m in metric_registry._hydrate(db, actor, tenant, rows, day)}


def _evaluate(body, metrics, department, day):
    """A previous decision cannot certify a new business meaning or a different report version."""
    flags, exclusions, current = [], [], []
    target = body.target.model_copy(update={"period": day})
    cell = None
    method, reasons, rollup = None, [], []
    for index, ref in enumerate(body.candidates):
        metric = metrics.get(ref.id)
        if not metric or metric["departmentId"] != department:
            flags.append(("选用" if index == 0 else "排除") + "的指标已撤回、未生效或不在当前范围。")
            continue
        current.append(metric)
        changed = metric["versionId"] != ref.versionId
        if changed:
            flags.append(f'{metric["name"]}已换为 v{metric["version"]}，需复核原选择。')
        if metric["underReview"]:
            flags.append(metric["name"] + " · " + " ".join(metric["blockedReasons"]))
        if index:
            exclusions.append(dict(id=ref.id, code=metric["code"], name=metric["name"], version=metric["version"],
                                   changed=changed, reason=ref.reason, timeBehavior=metric["timeBehavior"],
                                   definition=metric["definition"], filters=metric["filters"]))
            continue
        if changed or metric["underReview"]:
            continue
        if metric["timeBehavior"] != target.timeBehavior:
            flags.append("指标时间属性与需求不符，请区分时点、发生额、比率和均值。")
            continue
        location = ref.model_dump(exclude={"id", "versionId"})
        cell = next((r for r in metric["results"] if all(r[k] == v for k, v in location.items())), None)
        if not cell:
            flags.append("固定表样、位置或字段已变化，需重新选择。")
            continue
        spec = MetricSpec.model_validate({k: metric[k] for k in MetricSpec.model_fields if k != "results"} | {
            "results": [{k: v for k, v in r.items() if k not in {"bizName", "columnName", "tableName"}}
                        for r in metric["results"]]})
        decision = assess(spec, spec.results[metric["results"].index(cell)], target)
        method, reasons = decision["decision"], decision["reasons"]
        if method not in {"AGGREGATE", "DIRECT"}:
            flags.extend(reasons)
        rollup = [dim for dim in cell["dimensions"] if dim not in target.dimensions]
    return dict(flags=flags, method=method, reasons=reasons, rollup=rollup, cell=cell, excluded=exclusions,
                metrics=current, canCompare=len(current) == len(body.candidates))


def _project(db, actor, member, rows, *, period=None, detail=False):
    groups = defaultdict(set)
    payloads = {}
    for row in rows:
        body = payloads[row.id] = Submission.model_validate_json(row.proposal)
        groups[period or row.period].update(r.id for r in body.candidates)
    catalog = {day: _metrics(db, actor, member.tenant_id, day, ids) for day, ids in groups.items()}
    result = []
    for row in rows:
        day, body = period or row.period, payloads[row.id]
        evaluated = _evaluate(body, catalog[day], row.department_id, day)
        flags = evaluated["flags"]
        if not flags and evaluated["method"] != row.method:
            flags.append("可用的汇总方式已变化，需重新核对。")
        metric = next((m for m in evaluated["metrics"] if m["id"] == body.selected.id), None)
        # Never return frozen field names or old bindings on a changed scope.
        item = dict(id=row.id, title=row.title, departmentId=row.department_id,
                    departmentName=metric["departmentName"] if metric else None,
                    period=day, target=body.target.model_dump(mode="json"), method=row.method, status=row.status,
                    name=metric["name"] if metric else None, code=metric["code"] if metric else None,
                    revision=row.revision, mine=row.author_id == actor.id, flags=flags,
                    canUse=row.status == "APPROVED" and not flags, canCompare=evaluated["canCompare"],
                    updatedAt=row.updated_at.isoformat()+"Z")
        if detail:
            item.update(scope=body.scope, rationale=body.rationale, events=json.loads(row.events),
                        sourceId=row.source_id, metric=metric, excluded=evaluated["excluded"],
                        reasons=evaluated["reasons"], cell=evaluated["cell"], rollup=evaluated["rollup"],
                        candidates=[{"id": m["id"], "versionId": m["versionId"]} for m in evaluated["metrics"]])
        result.append(item)
    return result


def _page(db, actor, member, stmt, q, limit, offset, period):
    terms = list(dict.fromkeys(q.strip().split()))
    if len(terms) > 8:
        raise HTTPException(422, "请将检索词减少到 8 个以内。")
    if terms:
        stmt = stmt.join(MetricVersion, Case.version_id == MetricVersion.id).join(
            MetricIdentity, MetricVersion.metric_id == MetricIdentity.id)
        for term in terms:
            stmt = stmt.where(or_(*(col.icontains(term, autoescape=True) for col in
                                     (Case.title, MetricIdentity.code, MetricVersion.name, MetricVersion.system_code))))
    rows = db.scalars(stmt.order_by(Case.updated_at.desc(), Case.id).offset(offset).limit(limit + 1)).all()
    return {"code": "OK", "data": _project(db, actor, member, rows[:limit], period=period),
            "nextOffset": offset + limit if len(rows) > limit else None}


@router.get("")
def browse(actor: Actor, db: DB, period: date, q: Search = "", mine: bool = False,
           offset: Offset = 0, limit: Limit = 10):
    member = membership(db, actor)
    return _page(db, actor, member, _visible(actor, member, mine=mine), q, limit, offset, period)


@router.get("/{case_id}")
def detail(case_id: ID, period: date, actor: Actor, db: DB):
    member = membership(db, actor)
    row = _one(db, actor, member, case_id)
    return envelope(_project(db, actor, member, [row], period=period, detail=True)[0])


def _save(db, actor, row, action, note):
    row.updated_at = utc_now()
    row.revision += 1
    event = dict(action=action, note=note, at=row.updated_at.isoformat()+"Z")
    row.events = json.dumps([*json.loads(row.events), event], ensure_ascii=False)
    db.add(row)
    audit(db, actor, "METRIC_CASE_" + action.upper(), row.id, row.tenant_id)
    commit(db)
    return envelope(dict(id=row.id, status=row.status, revision=row.revision))


@router.post("", status_code=201)
def submit(body: Submission, actor: Actor, db: DB):
    agent_evidence.clean(body.model_dump(mode="json"))
    member = membership(db, actor, write=True)
    existing = db.scalar(_visible(actor, member, mine=True).where(Case.request_id == str(body.requestKey)))
    if existing:
        if Submission.model_validate_json(existing.proposal) != body:
            raise HTTPException(409, "重复请求的内容已变化，请另行送审。")
        return envelope(dict(id=existing.id, status=existing.status, revision=existing.revision))
    metrics = _metrics(db, actor, member.tenant_id, body.target.period, {r.id for r in body.candidates})
    if not all(r.id in metrics for r in body.candidates):
        raise HTTPException(404, "候选指标不可用，请刷新指标。")
    department = metrics[body.selected.id]["departmentId"]
    if any(m["departmentId"] != department for m in metrics.values()):
        raise HTTPException(422, "同一复用案例仅可包含同部门的指标。")
    if body.sourceId and _one(db, actor, member, body.sourceId).department_id != department:
        raise HTTPException(422, "来源案例不在本部门。")
    evaluated = _evaluate(body, metrics, department, body.target.period)
    if evaluated["flags"]:
        raise HTTPException(409, " ".join(evaluated["flags"]))
    row = Case(id=str(uuid4()), tenant_id=member.tenant_id, department_id=department,
               request_id=str(body.requestKey), source_id=body.sourceId, author_id=actor.id, title=body.title,
               period=body.target.period, version_id=body.selected.versionId,
               proposal=body.model_dump_json(), method=evaluated["method"], status="PENDING",
               events="[]", revision=0)
    return _save(db, actor, row, "submit", "")


@admin_router.get("")
def review_queue(departmentId: ID, actor: Actor, db: DB, status: Status | None = None, q: Search = "",
                 limit: Limit = 10, offset: Offset = 0):
    member = membership(db, actor)
    check_action(db, actor, member, departmentId, "review")
    stmt = _visible(actor, member, department=departmentId)
    if status:
        stmt = stmt.where(Case.status == status)
    return _page(db, actor, member, stmt, q, limit, offset, None)


@admin_router.get("/{case_id}")
def review_detail(case_id: ID, departmentId: ID, actor: Actor, db: DB):
    member = membership(db, actor)
    check_action(db, actor, member, departmentId, "review")
    row = _one(db, actor, member, case_id, departmentId)
    return envelope(_project(db, actor, member, [row], detail=True)[0])


@admin_router.post("/{case_id}/decision")
def decide(case_id: ID, departmentId: ID, body: Decision, actor: Actor, db: DB):
    agent_evidence.clean(body.note)
    member = membership(db, actor, write=True)
    check_action(db, actor, member, departmentId, "review")
    row = _one(db, actor, member, case_id, departmentId)
    if row.author_id == actor.id:
        raise HTTPException(403, "提交人不能自行审核。")
    required = "APPROVED" if body.action == "retire" else "PENDING"
    if row.status != required or row.revision != body.revision:
        raise HTTPException(409, "审核状态已变化，请刷新。")
    if body.action == "approve":
        flags = _project(db, actor, member, [row], detail=True)[0]["flags"]
        if flags:
            raise HTTPException(409, " ".join(flags))
    row.status = {"approve": "APPROVED", "return": "RETURNED", "retire": "RETIRED"}[body.action]
    if body.action != "retire":
        row.reviewer_id = actor.id
    return _save(db, actor, row, body.action, body.note)
