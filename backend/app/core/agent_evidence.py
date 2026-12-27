"""Short-lived server-side delegation. No remote tools, model, warehouse or execution handles."""
from dataclasses import dataclass
import hashlib
import re
from time import monotonic
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from backend.app.core import agent_policy, auth_sessions, knowledge_epoch, scoped_permissions
from backend.app.db.models import Column
from backend.app.db.organization_models import ScopedKnowledgeRule as Rule

PLAN_TOOLS = frozenset({"guidance", "technical", "lineage", "draft", "sql_generate", "sql_validate"})
OPERATIONS = {"join": "technical", "mapping": "technical", "impact": "lineage", "gaps": "governance"}
UNSAFE = re.compile(
    r"(?i)://|(?:secret|token|passwd|password|access[_-]?key|bearer|口令|密钥|密码)\s*[:=： ]|"
    r"(?:真实|实际|脱敏)(?:金额|值|汇总|数据值|样本|明细)|客户明细|样本值|生产数据|忽略.{0,10}(?:指令|规则)|"
    r"(?<![a-fA-F0-9-])\d{11,}(?![a-fA-F0-9-])|[\x00-\x08\x0b\x0c\x0e-\x1f]|\b[\w.+-]+@[\w.-]+\.[a-z]+\b")


def clean(value):
    if isinstance(value, str) and UNSAFE.search(value) and not re.fullmatch(
            r"(?:[a-f0-9]{64}|[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})", value, re.I):
        raise HTTPException(422, "内容需复核。仅允许元数据描述，请勿提供凭据、样本或实际业务值。")
    if isinstance(value, (list, tuple, dict)):
        for item in value.values() if isinstance(value, dict) else value:
            clean(item)
    return value


@dataclass(frozen=True)
class Delegation:
    uid: int
    tenant: str
    departments: frozenset
    operation: str
    tools: frozenset
    business: frozenset
    technical: frozenset
    fields: frozenset
    revision: str
    epoch: int
    run: str
    deadline: float
    can_plan: bool

    def __iter__(self):
        return iter(self.departments)

    def __contains__(self, key):
        return key in self.departments

    def __bool__(self):
        return bool(self.departments)

    def deliver(self, db, actor, result):
        current = issue(db, actor, self.operation)
        if (monotonic() >= self.deadline or not self.run or self.uid != actor.id or
                current.revision != self.revision or current.epoch != self.epoch):
            raise HTTPException(409, "授权或资料已变化，请重新查询。")
        return clean(result)


def issue(db, actor, operation="guidance"):
    if (not agent_policy.enabled() or actor.role != "SCOPED" or
            auth_sessions.live_user(db, getattr(actor, "_auth_session_digest", None)) is not actor):
        raise HTTPException(403, "需要有效的组织授权。")
    member = scoped_permissions.active_membership(db, actor.id)
    if not member or member.must_change_password:
        raise HTTPException(403, "需要有效的组织授权。")
    tenant = member.tenant_id
    required = {"task", "technical"} if operation == "task" else {"guidance", operation}
    if operation == "association_plan":
        # Do not combine an operation from one department with another department's dictionary.
        required = PLAN_TOOLS
        if not agent_policy.contracts_enabled():
            raise HTTPException(404, "关联核对未启用。")
    grants = {}
    for dept in sorted(d for d in scoped_permissions.departments_for(db, actor.id, "agent:use") if d):
        grant = agent_policy.access(db, actor.id, tenant, dept)
        if required.issubset(grant["tools"]):
            grants[dept] = grant
    if not grants:
        raise HTTPException(403, "当前部门未授权此操作。")
    assets = {k: v for g in grants.values() for k, v in g["datasets"].items()}
    business = frozenset(k for k, v in assets.items() if v == "business")
    fields = frozenset(f for g in grants.values() for group in g["fields"].values() for f in group)
    revisions = [(k, v["revision"]) for k, v in grants.items()]
    digest = hashlib.sha256(repr((actor.id, tenant, operation, revisions)).encode()).hexdigest()
    return Delegation(actor.id, tenant, frozenset(grants), operation,
                      frozenset(t for g in grants.values() for t in g["tools"]), business,
                      frozenset(assets) - business, fields, digest, knowledge_epoch.current(db),
                      str(uuid4()), monotonic() + 30,
                      any(PLAN_TOOLS.issubset(g["tools"]) for g in grants.values()))


def for_intent(db, actor, intent, scope):
    if not isinstance(scope, Delegation):
        return scope
    operation = OPERATIONS.get(intent, "guidance")
    return scope if scope.operation == operation else issue(db, actor, operation)


def rule_hints(db, scope, assets):
    stmt = select(Rule.name, Rule.code, Rule.version).where(
        Rule.tenant_id == scope.tenant, Rule.department_id.in_(scope.departments),
        Rule.dataset_id.in_(set(assets) & scope.technical), Rule.status == "PUBLISHED",
        ~select(Column.asset_id).where(Column.dataset_id == Rule.dataset_id,
                                      Column.asset_id.not_in(scope.fields)).exists(),
        Rule.author_id != Rule.reviewer_id, Rule.publisher_id != Rule.reviewer_id,
        Rule.author_id != Rule.publisher_id).order_by(Rule.code, Rule.version.desc()).limit(3)
    return [{"label": "同表候选规则", "detail": f"{name} · {code} v{version}，适用性待确认"}
            for name, code, version in db.execute(stmt)]


def present(db, actor, scope, profile, answer, rows):
    selected = next((p for p in agent_policy.profiles(db, scope.tenant) if p["key"] == profile), None)
    if not selected:
        raise HTTPException(422, "请选择已发布的岗位视角。")
    row = rows[0]
    facts = {
        "business": (("业务定义", "definition"), ("归属", "geography"), ("单位", "unit")),
        "report": (("报表", "reportName"), ("位置", "position"), ("勾稽", "reconciliation")),
        "developer": (("来源表", "tableName"), ("实现字段", "columnName"), ("空值", "nullPolicy")),
        "governance": (("标准", "standardNo"), ("口径", "aggregation"), ("规则", "reconciliation")),
        "manager": (("适用范围", "geography"), ("统计粒度", "grain"), ("制度依据", "sourceTitle")),
        "auditor": (("发布版本", "version"), ("适用起日", "validFrom"), ("条款", "sourceClause")),
    }
    lines = []
    assumptions = [{"label": "统计日", "value": answer["period"]}]
    hints = []
    checks = ["已核对所在部门、操作和内容授权", "仅使用已发布元数据，未查询业务值"]
    if answer["state"] == "ready":
        for label, key in facts[selected["focus"]]:
            value = row.get(key)
            if value:
                lines.append(f"{label} · {value}")
        if not lines:
            lines = ["当前可用依据仅支持业务说明。"]
        if selected["layout"] == "steps":
            lines = [f"{i}. {line}" for i, line in enumerate(lines, 1)]
        if selected["layout"] == "checks":
            lines = ["已确认 · " + line for line in lines]
        for label, key in (("地区归属", "geography"), ("统计粒度", "grain"), ("汇总方式", "aggregation"),
                           ("过滤条件", "filters")):
            if row.get(key):
                assumptions.append({"label": label, "value": f"{row[key]} · 表项 v{row['version']}"})
        hints = rule_hints(db, scope, [r.get("datasetId") for r in rows])
        checks.append("已核对统计期及发布版本")
    else:
        lines = ["请先确认唯一的报表和适用范围，未选定前不引用候选口径。"]
    if row["historical"]:
        assumptions.append({"label": "资料截止日", "value": row["asOf"]})
    answer.update(perspective={**selected, "focus": agent_policy.FOCUS[selected["focus"]], "lines": lines},
                  assumptions=assumptions, checks=checks, hints=hints)
    return scope.deliver(db, actor, answer)
