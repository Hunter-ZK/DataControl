"""Evidence-only answers. The caller supplies a session, never identity or data rows."""
from datetime import date, timedelta
import hashlib
import json
import os
import re
from typing import Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from backend.app.core import agent_evidence, agent_policy, access_policy, auth_sessions, report_service, scoped_permissions as policy
from backend.app.db.application_models import AuditLog
from backend.app.db.guidance_models import GuidanceRun

TOOLS = {
    "lookup": ("resolve_report_item", "查找适用表项"),
    "source": ("read_evidence", "核对制度出处"),
    "compare": ("compare_definitions", "比较统计口径"),
    "join": ("check_join_contract", "核对关联约束"),
    "impact": ("trace_report_impact", "核对同源表项"),
    "reconcile": ("read_reconciliation", "核对勾稽关系"),
    "gaps": ("inspect_knowledge_gaps", "识别依据缺口"),
    "mapping": ("map_report_field", "核对取数字段"),
}
FIELDS = ("itemId", "versionId", "version", "reportCode", "reportName", "itemCode",
          "name", "definition", "geography", "unit", "grain", "aggregation", "filters",
          "nullPolicy", "datasetId", "columnId", "tableName", "columnName", "sourceTitle", "sourceClause",
          "joinContract", "reconciliation", "validFrom", "validTo", "citation", "publishedAt")


class Ask(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    requestKey: UUID
    profile: str = Field(default="business", max_length=24)
    itemVersionId: str | None = Field(default=None, min_length=1, max_length=36)
    asOf: str | None = Field(default=None, max_length=40)
    period: date
    rightPeriod: date | None = None
    intent: Literal["auto", "lookup", "source", "compare", "join", "impact", "reconcile",
                    "gaps", "mapping"] = "auto"
    itemId: str | None = Field(default=None, min_length=1, max_length=36)
    rightId: str | None = Field(default=None, min_length=1, max_length=36)
    query: str = Field(default="", max_length=128)
    question: str = Field(default="", max_length=500)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    requestKey: UUID
    profile: str = Field(default="business", max_length=24)
    revision: int = Field(ge=1)
    itemId: str = Field(min_length=1, max_length=36)


def scope(db, actor):
    if (not access_policy.scoped_pilot() or access_policy.ENV not in {"test", "development", "staging"}
            or os.getenv("DATACONTROL_SCOPED_GUIDANCE") != "1"):
        raise HTTPException(404, "指引服务未启用")
    if actor.role != "SCOPED" or auth_sessions.live_user(db, getattr(actor, "_auth_session_digest", None)) is not actor:
        raise HTTPException(401, "登录已失效")
    member = policy.active_membership(db, actor.id)
    available = (policy.departments_for(db, actor.id, "asset:read")
                 & policy.departments_for(db, actor.id, "agent:use"))
    if member:
        available = policy.trial_departments(member.tenant_id, available, "GUIDANCE")
    if not member or member.must_change_password or not available:
        raise HTTPException(403, "需要同一部门的资产读取与智能指引权限")
    return member.tenant_id, agent_evidence.issue(db, actor) if agent_policy.enabled() else available


_WHEN = r"(?:从|自|于)?(?:哪一?[天日]|什么时候|何时|哪(?:个)?日期|何日|几月几号)(?:起|开始)?"
_EFFECTIVE = re.compile(
    rf"(?:开始)?{_WHEN}(?:开始|正式)?(?:生效|施行|执行|实施|适用)|"
    rf"(?:生效|施行|执行|实施|适用)(?:时间|日期|日|期)?(?:是|从)?{_WHEN}|"
    r"(?:执行|生效|施行|适用)(?:时间|日期|日|期)"
)
_MAPPING = re.compile(
    r"(?:数据|字段)?(?:来源表|源表|出处表|底表|表名|取数字段|来源字段|取数表|物理表)"
    r"(?:是|为|叫|在哪)?(?:什么|哪一?[个张]|哪些|哪个|哪张|哪)?(?:字段|表)?|"
    r"(?:取自|来自|源自|来源于|出自|从|在|用|查)?哪(?:一)?(?:张|个|些)?(?:数据|物理)?(?:表|字段)"
    r"(?:里|上|中)?(?:取数|取|查到|查|获取)?|字段|取数|查表"
)
_RESTRICTED = re.compile(
    r"实际值|(?:实际|真实).{0,12}(?:值|余额|金额|数据|数额)|查余额|给出.*金额|多少|几(?:元|亿|万)|"
    r"跑数|运行|执行|生产库|明细数据|客户名单|(?:导出|查询)(?:明细|数值)|"
    r"\b(?:select|insert|update|delete|drop|execute)\b|sql", re.I
)


def _validate_question(text):
    # Exempt only a date phrase, never its surrounding actions or value requests.
    compact = re.sub(r"\s+", "", text)
    if (_RESTRICTED.search(_EFFECTIVE.sub("", compact)) or re.search(r"执行(?:查询|脚本|任务|作业)", compact)
            or re.search(r"\b(?:select|insert|update|delete|drop|execute)\b", text, re.I)):
        raise HTTPException(422, "只提供已发布元数据、口径与取数依据，无法提供实际数值或执行查询。")


def _term(question):
    text = _MAPPING.sub("", _EFFECTIVE.sub("", re.sub(r"\s+", "", question)))
    return re.sub(
        r"请问|请帮我|帮我|查询|查一下|如何|哪里|是什么|怎么|来自|口径|有什么|地区归属|"
        r"对比|比较|差异|出处|依据|勾稽|关联|影响|制度|规则|条款|请告诉我|这个指标|[？?。！!，,、]", "",
        text).strip("的呢是")


def plan(body):
    question = re.sub(r"\s+", "", body.question)
    _validate_question(body.question)
    _validate_question(body.query)
    if body.rightId or body.rightPeriod:
        return "compare"
    if body.intent != "auto":
        return body.intent
    if _EFFECTIVE.search(question):
        return "source"
    for terms, action in [
        ("差异|比较|对比|一致|可比|不同", "compare"), ("关联|连接|join", "join"),
        ("勾稽|校验|平衡", "reconcile"), ("影响|下游|引用了", "impact"),
        ("缺失|完整性|缺口", "gaps"), (_MAPPING.pattern, "mapping"),
        ("条款|出处|制度|依据", "source")
    ]:
        if re.search(terms, question, re.I):
            return action
    return "lookup"


def _pick(db, actor, period, item_id, departments, as_of=None):
    row = report_service.resolve(db, actor, item_id, period, as_of=as_of, department_ids=departments)
    if row["departmentId"] not in departments:
        raise HTTPException(404, "无可用表项")
    return row


def _references(db, actor, body, departments, intent):
    departments = agent_evidence.for_intent(db, actor, intent, departments)
    if body.itemVersionId and not body.itemId:
        raise HTTPException(422, "请同时绑定表项和版本。")
    if body.itemId:
        left = _pick(db, actor, body.period, body.itemId, departments, body.asOf)
        if body.itemVersionId and left["versionId"] != body.itemVersionId:
            raise HTTPException(409, "绑定版本已变化，请重新选择。")
        rows = [left]
        if intent == "compare":
            if not body.rightId and not body.rightPeriod:
                raise HTTPException(422, "请指定比较表项或另一个统计日期。")
            rows.append(_pick(db, actor, body.rightPeriod or body.period, body.rightId or body.itemId, departments, body.asOf))
    else:
        if body.rightId or body.rightPeriod:
            raise HTTPException(422, "请先指定基准表项。")
        term = body.query or _term(body.question)
        if not term or len(term) > 128:
            raise HTTPException(422, "请给出具体的表项名称、报表编码或字段名。")
        page = report_service.search(db, actor, body.period, q=term, limit=12, as_of=body.asOf, department_ids=departments)
        rows = page["data"]
        if not rows:
            raise HTTPException(404, "所选日期和权限范围内没有可引用的已发布依据，请核对检索词或反馈缺口。")
        if page["total"] > 12:
            raise HTTPException(422, "超过 12 个候选，请补充报表或表项编码缩小范围。")
        if intent == "compare" and len(rows) != 2:
            raise HTTPException(422, "比较需要两个明确的表项，请指定基准和对照。")
    if any(row["departmentId"] not in departments for row in rows):
        raise HTTPException(404, "无可用表项")
    # Do not silently reduce an ambiguous search to one answer by removing the
    # disputed candidate. Only a resolved selection may serve as evidence.
    if len(rows) == 1 or intent == "compare":
        for row in rows:
            report_service.require_reference(row)
    extra = {"asOf": body.asOf} if body.asOf else {}
    if isinstance(departments, agent_evidence.Delegation):
        departments.deliver(db, actor, rows)
        extra["authorization"] = departments.revision
        extra["runId"] = departments.run
    return [{"item": row["itemId"], "version": row["versionId"], **extra} for row in rows]


def owned(db, actor, key):
    tenant, departments = scope(db, actor)
    run = db.scalar(select(GuidanceRun).where(
        GuidanceRun.id == key, GuidanceRun.user_id == actor.id, GuidanceRun.tenant_id == tenant,
        GuidanceRun.intent.in_(TOOLS),
        GuidanceRun.expires_at > auth_sessions.now()).execution_options(populate_existing=True))
    if not run:
        raise HTTPException(404, "指引已过期或不可见")
    return run, agent_evidence.for_intent(db, actor, run.intent, departments)


def recheck(db, actor, run, departments):
    rows = []
    for i, ref in enumerate(json.loads(run.references_json)):
        if run.selected and ref["item"] != run.selected:
            continue
        period = run.right_period if i and run.intent == "compare" else run.period
        try:
            row = _pick(db, actor, period, ref["item"], departments, ref.get("asOf"))
            if isinstance(departments, agent_evidence.Delegation):
                if ref.get("authorization") != departments.revision:
                    raise HTTPException(409, "授权已变化。")
                if ref.get("asOf") and _pick(db, actor, period, ref["item"], departments)["versionId"] != ref["version"]:
                    raise HTTPException(409, "旧版依据已失效。")
        except HTTPException as exc:
            if exc.status_code not in (404, 409, 410):
                raise
            raise HTTPException(409, "依据或授权已变化，请重新查询。") from None
        if row["versionId"] != ref["version"]:
            raise HTTPException(409, "适用版本已变化，原答案已失效。")
        rows.append(row)
    if not rows:
        raise HTTPException(409, "原选择失效")
    if len(rows) == 1 or run.intent == "compare":
        for row in rows:
            report_service.require_reference(row)
    return rows


def render(db, actor, key, profile="business"):
    run, departments = owned(db, actor, key)
    rows = recheck(db, actor, run, departments)
    answer = _answer(db, actor, run, departments, rows)
    if isinstance(departments, agent_evidence.Delegation):
        return agent_evidence.present(db, actor, departments, profile, answer, rows)
    return answer


def _answer(db, actor, run, departments, rows):
    left = rows[0]
    intent = run.intent
    answer = dict(id=run.id, revision=run.revision, intent=intent, period=run.period.isoformat(),
                  rightPeriod=run.right_period.isoformat(), tool=TOOLS[intent][0], label=TOOLS[intent][1],
                  state="ready", evidence=[], choices=[], dimensions=[], notes=[], related=[],
                  expiresAt=run.expires_at.isoformat() + "Z", sqlExecuted=False)
    if len(rows) > 1 and intent != "compare":
        answer.update(state="clarify", summary="找到多个适用表项，请先确认报表和适用范围。",
                      choices=[{k: r[k] for k in ("itemId", "reportCode", "itemCode", "reportName",
                                                  "geography", "name", "position", "version",
                                                  "validFrom", "validTo", "underReview")} for r in rows])
        return answer
    if intent == "compare":
        pair = report_service.compare(db, actor, left["itemId"], rows[1]["itemId"],
                                      run.period, run.right_period, department_ids=departments,
                                      as_of=left["asOf"] if left["historical"] else None)
        if [pair[k]["versionId"] for k in ("left", "right")] != [r["versionId"] for r in rows]:
            raise HTTPException(409, "依据已更新，请重新比较。")
        for row in (pair["left"], pair["right"]):
            report_service.require_reference(row)
        answer["dimensions"] = pair["dimensions"]
        answer["comparable"] = pair["comparable"]
        changes = [d["label"] for d in pair["dimensions"] if d["status"] != "same"]
        summary = "两项在已核对的维度上可比。" if pair["comparable"] else "两项不能直接合并或替代。"
        if changes:
            answer["notes"].append("差异或待核维度包括" + "、".join(changes))
    elif intent == "source":
        end = f"至 {left['validTo']} 前适用" if left["validTo"] else "起适用，未登记截止日"
        summary = f"该表项口径自 {left['validFrom']} {end}。"
        answer["notes"] = [left["sourceTitle"] + " · " + left["sourceClause"],
                           "适用期来自已发布的表项版本。制度全文的施行日期需以原文为准。"]
    elif intent == "join":
        summary = left["joinContract"] or "缺少核准的关联条件，停止推荐。"
        answer["notes"].append("检查关联键、方向、粒度及一对多放大风险。血缘本身不能授权关联。")
    elif intent == "reconcile":
        summary = left["reconciliation"] or "尚未发布勾稽条件，需业务人员补充。"
        answer["notes"].append("仅列示规则，未核验任何实际报送值。")
    elif intent == "impact":
        page = report_service.search(db, actor, run.period, dataset_id=left["datasetId"], limit=50,
                                     as_of=left["asOf"] if left["historical"] else None,
                                     department_ids=departments)
        answer["related"] = [{k: row[k] for k in ("itemId", "reportCode", "position", "name", "columnName", "underReview")}
                             for row in page["data"] if row["departmentId"] in departments]
        summary = f"当前授权内共 {page['total']} 项引用同一张表，含当前项，最多展示 50 项。"
    elif intent == "mapping":
        summary = f"按{left['grain']}使用 {left['tableName']}.{left['columnName']}，地区按{left['geography']}。"
        answer["notes"] = [left["aggregation"], left["filters"] or "未注明过滤条件，请先复核。"]
    elif intent == "gaps":
        missing = [label for key, label in (("sourceClause", "制度条款"), ("joinContract", "关联条件"),
                   ("reconciliation", "勾稽规则"), ("nullPolicy", "空值规则"), ("filters", "过滤条件"))
                   if not left.get(key)]
        summary = "待补充或确认不适用的内容包括" + "、".join(missing) if missing else "已配置被检查的五类信息。"
    else:
        summary = f"{left['name']}按{left['geography']}归属，统计粒度为{left['grain']}，单位为{left['unit']}。"
        answer["notes"] = [left["definition"], left["aggregation"]]
    answer["summary"] = summary
    answer["evidence"] = [{k: row.get(k) for k in FIELDS} for row in rows]
    return answer


def ask(db, actor, body):
    tenant, departments = scope(db, actor)
    if agent_policy.enabled():
        agent_evidence.clean([body.question, body.query])
        if body.profile not in agent_policy.DEFAULTS:
            raise HTTPException(422, "请选择已发布的岗位视角。")
    fingerprint = hashlib.sha256(body.model_dump_json(exclude={"profile"}).encode()).hexdigest()
    request_key = str(body.requestKey)
    stmt = select(GuidanceRun).where(GuidanceRun.user_id == actor.id, GuidanceRun.request_key == request_key)
    run = db.scalar(stmt)
    if not run:
        intent = plan(body)
        refs = _references(db, actor, body, departments, intent)
        now = auth_sessions.now()
        run = GuidanceRun(id=str(uuid4()), tenant_id=tenant, user_id=actor.id, intent=intent,
                          period=body.period, right_period=body.rightPeriod or body.period,
                          request_key=request_key, fingerprint=fingerprint, references_json=json.dumps(refs),
                          created_at=now, expires_at=now + timedelta(hours=24))
        db.add(run)
        db.add(AuditLog(user_id=actor.id, action="GUIDANCE_ASK", target_type="GUIDANCE", target_id=run.id))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            run = db.scalar(stmt)
    if not run or run.fingerprint != fingerprint or run.tenant_id != tenant:
        raise HTTPException(409, "请求标识已复用，请重新发起。")
    return render(db, actor, run.id, body.profile)


def decide(db, actor, key, body):
    run, departments = owned(db, actor, key)
    # A lost receipt may be retried from another tab with a new transport key.
    # Replay the same transition only, rechecking the owner's live evidence.
    if run.selected == body.itemId and run.revision == body.revision + 1:
        return render(db, actor, key, body.profile)
    rows = recheck(db, actor, run, departments)
    if (run.intent == "compare" or run.selected or run.revision != body.revision or len(rows) < 2
            or body.itemId not in {r["itemId"] for r in rows}):
        raise HTTPException(409, "候选或版本不匹配，请刷新。")
    report_service.require_reference(next(row for row in rows if row["itemId"] == body.itemId))
    count = db.execute(update(GuidanceRun).where(GuidanceRun.id == run.id,
                        GuidanceRun.user_id == actor.id, GuidanceRun.revision == body.revision,
                        GuidanceRun.selected.is_(None)).values(
                        selected=body.itemId, decision_key=str(body.requestKey), revision=body.revision + 1))
    if count.rowcount != 1:
        db.rollback()
        current, _ = owned(db, actor, key)
        if current.selected == body.itemId and current.revision == body.revision + 1:
            return render(db, actor, key, body.profile)
        raise HTTPException(409, "该选择已被处理。")
    db.add(AuditLog(user_id=actor.id, action="GUIDANCE_DECISION", target_type="GUIDANCE", target_id=key))
    db.commit()
    return render(db, actor, key, body.profile)
