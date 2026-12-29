"""Live, department-bound projections for the opt-in metadata assistant.

An audience profile is presentation only. Never use its key or labels to grant capabilities.
"""
import hashlib
import json
import os
from uuid import uuid4

from sqlalchemy import and_, func, or_, select

from backend.app.core import access_policy, auth_sessions, scoped_permissions as scoped
from backend.app.db.agent_policy_models import AgentClassification, AgentException, AgentProfileVersion, AgentToolGrant
from backend.app.db.models import Column, Dataset
from backend.app.db.organization_models import AssetScope, Membership, OrganizationAudit

TOOLS = {"guidance": "口径指引", "metric": "指标复用", "technical": "技术结构",
         "lineage": "加工血缘", "sql_generate": "起草 SQL", "sql_validate": "静态校验",
         "governance": "治理核对", "draft": "方案草稿", "task": "后台任务"}
LEVELS = {"business": "业务说明", "technical": "技术结构", "restricted": "受限", "unclassified": "未分级"}
FOCUS = {"business": "说明业务定义、统计时点与适用范围。", "report": "核对报表口径、统计周期和复用条件。",
         "developer": "说明来源、字段与静态校验前提。", "governance": "核对标准、责任归属和待处理差异。",
         "manager": "概括决策依据、影响范围与待确认事项。", "auditor": "列出依据版本、适用期和核验缺口。"}
LAYOUT = {"summary": "先给结论，再列依据。", "steps": "按处理顺序列出步骤。", "checks": "按已确认和待核对分组。"}
EXAMPLES = {"definition": "这个指标的业务定义是什么？", "reuse": "这个报表项能否复用已有指标？",
            "source": "如何核对来源表和字段？", "standard": "需要确认哪些标准口径？",
            "impact": "口径调整会影响哪些环节？", "evidence": "本次判断使用了哪个版本的依据？"}
# Labels, baseline layout and synthetic sample. Version 1 is always available for reviewed rollback.
DEFAULTS = {"business": ("业务人员", "summary", "definition"), "report": ("报表人员", "checks", "reuse"),
            "developer": ("开发人员", "steps", "source"), "governance": ("治理人员", "checks", "standard"),
            "manager": ("管理人员", "summary", "impact"), "auditor": ("审计人员", "checks", "evidence")}


def enabled():
    return os.getenv("DATACONTROL_AGENT_V2") == "1"


def contracts_enabled():
    return (enabled() and access_policy.scoped_pilot() and
            os.getenv("DATACONTROL_METADATA_CONTRACTS") == "1")


def profile_view(key, row=None):
    label, layout, example = DEFAULTS[key]
    focus = key
    if row is not None:
        focus, layout, example = row.focus, row.layout, row.example
    return {"key": key, "label": label, "instruction": FOCUS[focus] + LAYOUT[layout],
            "version": row.version if row else 1, "focus": focus, "layout": layout,
            "exampleKey": example, "example": EXAMPLES[example]}


def profiles(db, tenant_id):
    published = {}
    if enabled() and access_policy.scoped_pilot():
        p = AgentProfileVersion
        latest = select(p.profile, func.max(p.version).label("version")).where(
            p.tenant_id == tenant_id, p.status == "published", p.reviewer_id.is_not(None),
            p.reviewer_id != p.author_id).group_by(p.profile).subquery()
        rows = db.scalars(select(p).join(latest, (latest.c.profile == p.profile) &
                                       (latest.c.version == p.version)).where(p.tenant_id == tenant_id)
                          .execution_options(populate_existing=True))
        published = {r.profile: r for r in rows}
    return [profile_view(key, published.get(key)) for key in DEFAULTS]


def _revision(*parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def scoped_datasets(tenant_id, department_id):
    return select(Dataset.asset_id).join(AssetScope, AssetScope.dataset_id == Dataset.asset_id).where(
        Dataset.owner_tenant_id == tenant_id, Dataset.status == "ONLINE",
        AssetScope.tenant_id == tenant_id, AssetScope.department_id == department_id)


def _granted_assets(db, uid, tenant_id, dept, technical, stamp):
    c, a = AgentClassification, AgentException
    visible, fields, evidence = {}, {}, []
    exceptions = {}
    if technical:
        approvals = db.execute(select(a.dataset_id, a.field_id, a.classification_revision, a.id).where(
            a.tenant_id == tenant_id, a.department_id == dept, a.user_id == uid, a.status == "approved",
            a.author_id != uid, a.reviewer_id != uid, a.reviewer_id != a.author_id, a.expires_at > stamp))
        for dataset, field, rev, key in approvals:
            exceptions.setdefault((dataset, field, rev), []).append(key)
    stmt = select(c.dataset_id, c.field_id, c.level, c.revision).where(
        c.tenant_id == tenant_id, c.department_id == dept,
        c.dataset_id.in_(scoped_datasets(tenant_id, dept)), c.level != "unclassified")
    if technical:
        stmt = stmt.where(or_(c.field_id == "", select(Column.asset_id).where(
            Column.asset_id == c.field_id, Column.dataset_id == c.dataset_id).exists()))
    else:
        stmt = stmt.where(c.field_id == "")
    for dataset, field, level, revision in db.execute(stmt.order_by(c.dataset_id, c.field_id)):
        approved = sorted(exceptions.get((dataset, field, revision), []))
        if level == "restricted" and not approved:
            continue
        if not field:
            if level not in ("business", "technical", "restricted"):
                continue
            visible[dataset] = level if technical else "business"
            fields[dataset] = []
        elif visible.get(dataset) in ("technical", "restricted") and level in ("technical", "restricted"):
            fields[dataset].append(field)
        else:
            continue
        evidence.append((dataset, field, revision, approved))
    return visible, fields, evidence


def access(db, uid, tenant_id, department_id):
    """Compute a fresh grant, not a reusable substitute for checking it again at delivery."""
    identity = (uid, tenant_id, department_id)
    denied = {"tools": [], "datasets": {}, "fields": {}, "revision": _revision(identity, "denied")}
    if not enabled() or not access_policy.scoped_pilot() or not department_id:
        return denied
    sources = scoped.agent_sources(db, uid, tenant_id, department_id)
    if {r["permission"] for r in sources} != {"agent:use", "asset:read"}:
        return denied
    stamp = auth_sessions.now()
    grant = db.get(AgentToolGrant, (tenant_id, department_id, uid), populate_existing=True)
    if not grant or (grant.expires_at and grant.expires_at <= stamp):
        return denied
    granted = set(grant.tools.split(",")) & TOOLS.keys()
    guidance = "guidance" in granted and scoped.trial_departments(tenant_id, {department_id}, "GUIDANCE")
    work = {"task", "technical", "sql_validate"} <= granted and scoped.trial_departments(
        tenant_id, {department_id}, "WORK")
    if not work:
        granted.discard("task")
    if not guidance:
        # The independently gated worker also needs its own technical prerequisites.
        # No guidance or metric operation can be selected through this projection.
        granted &= {"task", "technical", "sql_validate", "sql_generate", "draft"} if work else set()
    if not access_policy.metrics_enabled():
        granted.discard("metric")
    if "technical" not in granted:
        granted -= {"lineage", "sql_generate", "sql_validate"}
    if not granted:
        return denied
    visible, fields, evidence = _granted_assets(db, uid, tenant_id, department_id, "technical" in granted, stamp)
    # Role IDs are deterministic. Include the audit generation so revoke + regrant
    # never makes a previous run current again, even with identical final grants.
    audit = OrganizationAudit
    generation = db.scalar(select(func.max(audit.id)).where(audit.tenant_id == tenant_id, or_(
        audit.action.in_(("TENANT_ENABLED", "TENANT_DISABLED", "AGENT_PROFILE_PUBLISH")),
        and_(audit.action.in_(("ROLE_BIND", "ROLE_UNBIND")),
             audit.object_id.in_([r["bindingId"] for r in sources])),
        and_(audit.action == "ROLE_UPDATE", audit.object_id.in_([r["role"] for r in sources])),
        and_(audit.action.like("MANAGED_USER_%"), audit.object_id == str(uid)))))
    tools = [key for key in TOOLS if key in granted]
    return {"tools": tools, "datasets": visible, "fields": fields,
            "revision": _revision(identity, sources, generation, grant.revision, tools, visible, evidence)}


def seed_demo(db, ids):
    """Initialize explicitly named synthetic fixtures once, preserving every subsequent admin decision."""
    if access_policy.ENV not in {"test", "development"}:
        raise RuntimeError("Synthetic policy seed is local-only")
    ids = set(ids)
    if not ids:
        return
    db.flush()
    scopes = db.execute(select(AssetScope.tenant_id, AssetScope.department_id, Dataset.asset_id)
                        .join(Dataset, Dataset.asset_id == AssetScope.dataset_id)
                        .where(Dataset.owner_tenant_id == AssetScope.tenant_id,
                               Dataset.asset_id.in_(ids), Dataset.status == "ONLINE")).all()
    if {s[2] for s in scopes} != ids:
        raise ValueError("Explicit synthetic dataset is outside the assigned online catalog")
    known = set(db.scalars(select(AgentClassification.dataset_id).where(
        AgentClassification.dataset_id.in_(ids), AgentClassification.field_id == "")))
    by_dataset = {key: [""] for key in ids - known}
    for dataset, field in db.execute(select(Column.dataset_id, Column.asset_id).where(
            Column.dataset_id.in_(list(by_dataset)))):
        by_dataset[dataset].append(field)
    for tenant, dept, dataset in scopes:
        db.add_all(AgentClassification(tenant_id=tenant, department_id=dept, dataset_id=dataset,
                  field_id=field, level="technical", revision=str(uuid4())) for field in by_dataset.get(dataset, []))
    for tenant, dept in {(s[0], s[1]) for s in scopes}:
        for uid in db.scalars(select(Membership.user_id).where(Membership.tenant_id == tenant)):
            if (not db.get(AgentToolGrant, (tenant, dept, uid)) and
                    {r["permission"] for r in scoped.agent_sources(db, uid, tenant, dept)} == {"asset:read", "agent:use"}):
                db.add(AgentToolGrant(tenant_id=tenant, department_id=dept, user_id=uid,
                                      tools=",".join(TOOLS), revision=str(uuid4())))
    db.flush()


def composition_enabled():
    return contracts_enabled() and os.getenv("DATACONTROL_SCOPED_COMPOSE") == "1"
