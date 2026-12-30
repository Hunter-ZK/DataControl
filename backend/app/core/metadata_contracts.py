"""Versioned dictionary declarations. Never consult a warehouse or use rows to infer uniqueness.

A lineage edge is never a join. In the scoped catalog only the sanitized, reviewed
equality projection of a template is retained. No global SQL, literals or SQL text
are needed to nominate a candidate.
"""
from collections import defaultdict
from datetime import date
import hashlib
import json
import os
import re
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import and_, func, or_, select, update

from backend.app.core import access_policy, agent_evidence, agent_policy, auth_sessions
from backend.app.core.inventory_history import record
from backend.app.db.application_models import KnowledgeEpoch
from backend.app.db.metadata_contract_models import MetadataContract as Record
from backend.app.db.models import Column, Dataset, TableLineage, User
from backend.app.db.organization_models import AssetScope
from backend.app.db.report_models import ReportIssue, ReportItem, ReportVersion

UNAVAILABLE = "当前范围没有可用的元数据依据。"
CHANGED = "资料、适用期或上游版本已变化，请重新核对。"
ObjectId = Annotated[str, Field(min_length=1, max_length=32)]
FieldId = Annotated[str, Field(min_length=1, max_length=40)]
Label = Annotated[str, Field(min_length=1, max_length=160)]
Role = Annotated[str, Field(min_length=1, max_length=40)]
Fields = Annotated[list[FieldId], Field(max_length=32)]


def enabled():
    return agent_policy.contracts_enabled()


def require_enabled():
    if not enabled():
        raise HTTPException(404, "数据粒度与关联试点未启用。")


class Spec(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    datasetId: ObjectId
    baseVersion: int = Field(ge=0)
    source: Label
    validFrom: date
    validTo: date | None = None

    @model_validator(mode="after")
    def interval(self):
        if self.validTo is not None and self.validTo <= self.validFrom:
            raise ValueError("截止日期必须晚于生效日。")
        return self


class Inventory(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    office: Label | None = None
    business: Label | None = None
    shared: bool | None = Field(default=None, strict=True)
    objectType: Literal["TABLE", "VIEW"] | None = None
    updateMode: Label | None = None
    batch: Label | None = None
    asOf: date | None = None
    status: Literal["待采集", "待业务补充", "待确认", "已确认", "已停用", "采集失败"] | None = None


class FieldInfo(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    collection: Label | None = None
    validation: Label | None = None
    notes: Label | None = None
    formula: Label | None = None
    pseudocode: Label | None = None
    additive: Literal["可加", "半可加", "不可加"] | None = None
    aggregation: Literal["sum", "weighted", "distinct", "count"] | None = None
    weight: FieldId | None = None
    groupBy: FieldId | None = None
    partitionValues: list[Role] = Field(default_factory=list, max_length=5000)
    status: Literal["待补充", "待确认", "已确认"] | None = None


class DatasetSpec(Spec):
    inventory: Inventory | None = None
    fieldInfo: dict[FieldId, FieldInfo] = Field(default_factory=dict, max_length=2048)
    grain: Label
    keys: Annotated[list[FieldId], Field(min_length=1, max_length=32)]
    roles: dict[FieldId, Role] = Field(max_length=2048)
    fieldKinds: dict[FieldId, Literal["dimension", "measure", "identifier", "time", "attribute", "technical", "code", "business"]] = Field(
        default_factory=dict, max_length=2048)
    dateFormats: dict[FieldId, Literal["DATE", "YYYY-MM-DD", "YYYYMMDD", "YYYYMM", "YYYY", "MM", "DD", "manual"]] = Field(
        default_factory=dict, max_length=33)
    partitionDayOffset: int = Field(default=0, ge=-31, le=31, strict=True)
    unique: bool = Field(strict=True)
    tableType: Literal["snapshot", "incremental", "history", "dimension", "unknown"]
    partitionState: Literal["ordered", "none", "unknown"]
    partitionKeys: Fields = Field(default_factory=list)
    requiredPartition: bool = Field(default=False, strict=True)
    businessDate: FieldId | None = None
    snapshotCycle: Literal["day", "month", "quarter", "none"] = "none"
    windowStart: FieldId | None = None
    windowEnd: FieldId | None = None
    snapshotMeasures: Fields = Field(default_factory=list)
    distinctKeys: Fields = Field(default_factory=list)

    @model_validator(mode="after")
    def coherent(self):
        for ids in (self.keys, self.partitionKeys, self.snapshotMeasures, self.distinctKeys):
            if len(ids) != len(set(ids)):
                raise ValueError("字段不可重复。")
        if (self.partitionState == "ordered") != bool(self.partitionKeys):
            raise ValueError("已知分区必须按顺序指定分区字段。")
        if self.requiredPartition and not self.partitionKeys:
            raise ValueError("必填分区需先登记有序分区字段。")
        if not set(self.dateFormats) <= set(self.partitionKeys) | {self.businessDate}:
            raise ValueError("仅可给统计日或分区登记存储格式。")
        if self.businessDate and self.dateFormats.get(self.businessDate) in {"manual", "YYYY", "MM", "DD"}:
            raise ValueError("统计日期需明确完整的日期或年月格式。")
        if self.partitionDayOffset and (not self.partitionKeys or self.businessDate in self.partitionKeys):
            raise ValueError("统计日期兼作分区时不能设置日期偏移。")
        if self.fieldKinds.get(self.businessDate, "technical") not in {"time", "technical"}:
            raise ValueError("统计日期应归为技术字段。")
        if any(self.fieldKinds.get(k, "measure") != "measure" for k in self.snapshotMeasures):
            raise ValueError("已登记的时点度量应归为指标字段。")
        if set(self.snapshotMeasures) & (set(self.partitionKeys) | {self.businessDate}):
            raise ValueError("技术分区或统计日期不能同时登记为时点指标。")
        for key, info in self.fieldInfo.items():
            if info.aggregation and (key in self.partitionKeys or key == self.businessDate):
                raise ValueError("分区或统计日期不能同时登记为聚合指标。")
            if info.groupBy and not info.aggregation:
                raise ValueError("请先指定聚合方式。")
            if bool(info.weight) != (info.aggregation == "weighted") or key in {info.weight, info.groupBy}:
                raise ValueError("加权指标须指定独立权重字段。")
            if info.aggregation == "sum" and info.additive == "不可加":
                raise ValueError("不可加指标不能直接求和。")
            if info.aggregation in {"sum", "weighted"} and self.fieldKinds.get(key) != "measure":
                raise ValueError("求和与加权只适用于指标。")
            if info.groupBy and self.fieldKinds.get(info.groupBy) not in {"dimension", "code"}:
                raise ValueError("必要分组应为维度或码值字段。")
            if info.partitionValues and (key not in self.partitionKeys or len(set(info.partitionValues)) != len(info.partitionValues)):
                raise ValueError("请为分区字段登记不重复的分区值。")
        if self.tableType == "snapshot" and (not self.businessDate or self.snapshotCycle == "none"):
            raise ValueError("快照需明确业务日期和周期。")
        if self.tableType != "snapshot" and (self.snapshotCycle != "none" or self.snapshotMeasures):
            raise ValueError("只有快照表能指定快照周期和时点度量。")
        if self.tableType == "history":
            if not self.windowStart or not self.windowEnd or self.windowStart == self.windowEnd:
                raise ValueError("有效时间窗需指定不同的起止字段。")
        elif self.windowStart or self.windowEnd:
            raise ValueError("仅历史版本表可指定有效时间窗。")
        if not set(self.keys + self.snapshotMeasures + self.distinctKeys) <= self.roles.keys():
            raise ValueError("请明确所有联合键、去重列和时点度量的业务角色。")
        if set(self.snapshotMeasures) & set(self.keys + self.distinctKeys):
            raise ValueError("时点度量不能兼作业务键。")
        return self


class Pair(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    left: FieldId
    right: FieldId
    role: Role


class JoinSpec(Spec):
    targetId: ObjectId
    pairs: list[Pair] = Field(min_length=1, max_length=32)
    direction: Literal["left_to_right"]
    cardinality: Literal["one_to_one", "many_to_one", "unknown"]
    preserve: Literal["left"]
    aggregateSide: Literal["left"]
    nullPolicy: Literal["no_match"]
    timeAlignment: Literal["same_day"]
    templateId: str | None = Field(default=None, max_length=36)
    clauseId: str | None = Field(default=None, max_length=36)


def _json(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _stamp(*parts):
    return hashlib.sha256(_json(parts).encode()).hexdigest()


def _safe_labels(values):
    agent_evidence.clean(values)
    if any(re.search(r"(?i)(?:\b(?:select|from|insert|update|drop|delete|password|token|bearer)\b|"
                     r"[\r\n;<>{}]|--|/\*|(?:样本|账号|姓名|余额|金额|客户号)\s*[=:：]\s*\d)", v)
           for v in values):
        raise HTTPException(422, "仅可填写元数据说明与依据编号，不可提交脚本、样本或实际业务值。")


def _ids(payload):
    keys = set(payload["roles"]) | set(payload["partitionKeys"]) | set(payload.get("fieldKinds", {}))
    for key, info in payload.get("fieldInfo", {}).items():
        keys.add(key)
        keys.update(info[k] for k in ("weight", "groupBy") if info.get(k))
    return keys | {payload[k] for k in ("windowStart", "windowEnd", "businessDate") if payload.get(k)}


def dataset_digest(body, asset, fields):
    ids = _ids(body)
    if not ids <= fields.keys():
        raise HTTPException(404, UNAVAILABLE)
    numeric = set(body["snapshotMeasures"])
    for key, info in body.get("fieldInfo", {}).items():
        if info.get("aggregation") in {"sum", "weighted"}:
            numeric.add(key)
        if info.get("weight"):
            numeric.add(info["weight"])
    if any(not re.match(r"^(?:tinyint|smallint|int|bigint|decimal|double|float|numeric|integer|real|number)\b",
                        fields[i].data_type, re.I) for i in numeric):
        raise HTTPException(422, "时点度量需使用已登记的数值字段。")
    from backend.app.core.field_usage import validate_formats
    validate_formats(body, fields)
    def registered(f):
        return (f.asset_id, f.dataset_id, f.column_name, f.cn_name, f.data_type, f.standard_no,
                f.code_table_no, f.is_primary_key, f.biz_definition, f.unit)
    return _stamp(body, asset, [registered(fields[i]) for i in sorted(ids)])


def _key(row):
    return row.kind, row.dataset_id, row.target_id


def _interval(row, period):
    return period is None or (row.valid_from <= period and (row.valid_to is None or period < row.valid_to))


def _summary(row):
    return dict(datasetId=row.asset_id, tableName=row.table_name, bizName=row.biz_name, departmentId=row.department_id)


def _field(row):
    return dict(id=row.asset_id, name=row.column_name, label=row.cn_name or row.column_name,
                type=row.data_type, standardNo=row.standard_no, primaryKey=row.is_primary_key)


class Catalog:
    """Read one organization's metadata snapshot. Scope before hydration, paging, counts and links."""

    def __init__(self, db, tenant, departments, *, ticket=None, period=None, focus=None):
        self.db, self.tenant, self.period = db, tenant, period
        self.departments = tuple(departments)
        self.ticket = ticket
        d, s, c = Dataset, AssetScope, Column
        stmt = (select(d.asset_id, d.table_name, d.biz_name, s.department_id, d.workspace_code,
                       d.catalog_code, d.layer_code, d.grain, d.stat_caliber, d.biz_definition)
                .join(s, s.dataset_id == d.asset_id)
                .where(s.tenant_id == tenant, d.owner_tenant_id == tenant, s.department_id.in_(self.departments),
                       d.status == "ONLINE"))
        if ticket is not None:
            stmt = stmt.where(d.asset_id.in_(ticket.technical),
                              d.asset_id.in_(select(c.dataset_id).where(c.asset_id.in_(ticket.fields))))
        self.assets = {row.asset_id: row for row in db.execute(stmt)}
        if focus and focus not in self.assets:
            raise HTTPException(404, UNAVAILABLE)
        allowed = list(self.assets)
        material = select(Record).where(
            Record.tenant_id == tenant, Record.department_id.in_(self.departments),
            Record.dataset_id.in_(allowed), or_(Record.target_id == "", Record.target_id.in_(allowed)))
        if ticket is not None:
            material = material.where(Record.status == "approved")
        self.rows = [row for row in db.scalars(material.order_by(Record.version.desc())
                     .execution_options(populate_existing=True))
                     if self.assets[row.dataset_id].department_id == row.department_id and
                     (not row.target_id or self.assets[row.target_id].department_id == row.department_id)]
        self.active = {_key(r): r for r in self.rows if r.status == "approved" and _interval(r, period)}
        self.by_id = {r.id: r for r in self.rows}
        self.fields = defaultdict(dict)
        # Load only contracted tables and requested detail, never whole Dataset objects
        # (the catalog also has operational information unnecessary for the assistant).
        needed = {r.dataset_id for r in self.rows if r.kind == "dataset"}
        if focus:
            needed.add(focus)
        columns = (select(c.asset_id, c.dataset_id, c.column_name, c.cn_name, c.data_type,
                          c.standard_no, c.code_table_no, c.is_primary_key, c.biz_definition, c.unit)
                   .where(c.dataset_id.in_(needed)).order_by(c.dataset_id, c.ordinal_no, c.asset_id))
        if ticket is not None:
            columns = columns.where(c.asset_id.in_(ticket.fields))
        for col in db.execute(columns):
            self.fields[col.dataset_id][col.asset_id] = col
        self.matches = {}

    def asset(self, key):
        return dict(_summary(self.assets[key]), fields=[_field(f) for f in self.fields[key].values()])

    def definition(self, key):
        row = self.active.get(("dataset", key, ""))
        if row is not None and self.fresh(row):
            return row
        return None

    def _dataset_digest(self, body):
        key = body["datasetId"]
        return dataset_digest(body, tuple(self.assets[key]), self.fields[key])

    def clauses(self, key):
        """Bound the timeline first. A withdrawn successor must not revive an older clause."""
        item, v = ReportItem, ReportVersion
        next_day = func.lead(v.valid_from).over(partition_by=v.item_id, order_by=(v.valid_from, v.version))
        timeline = (select(v.id, func.coalesce(v.valid_to, next_day).label("valid_to"))
                    .join(item, item.id == v.item_id)
                    .where(item.tenant_id == self.tenant, item.department_id == self.assets[key].department_id,
                           v.published_at <= auth_sessions.now(), v.superseded_at.is_(None)).subquery())
        unresolved = select(ReportIssue.id).where(ReportIssue.version_id == v.id, ReportIssue.status == "OPEN")
        return (select(v.id, v.version, v.join_contract, v.valid_from, timeline.c.valid_to, v.revision,
                       item.report_code, item.item_code, v.column_id)
                .join(timeline, timeline.c.id == v.id).join(item, item.id == v.item_id)
                .join(Column, Column.asset_id == v.column_id)
                .where(v.dataset_id == key, v.table_name == self.assets[key].table_name,
                       v.column_id.in_(self.fields[key]), Column.dataset_id == key, Column.column_name == v.column_name,
                       v.status == "PUBLISHED", v.withdrawn_at.is_(None), v.reviewer_id.is_not(None),
                       v.publisher_id.is_not(None), func.trim(v.source_title) != "", func.trim(v.source_clause) != "",
                       v.join_contract != "", ~unresolved.exists())
                .order_by(v.published_at.desc(), v.id))

    def signature(self, kind, body):
        key = body["datasetId"]
        if key not in self.assets:
            raise HTTPException(404, UNAVAILABLE)
        if kind == "dataset":
            return self._dataset_digest(body)
        target = body["targetId"]
        if (key == target or target not in self.assets
                or self.assets[target].department_id != self.assets[key].department_id):
            raise HTTPException(404, UNAVAILABLE)
        left, right = self.definition(key), self.definition(target)
        if not left or not right:
            raise HTTPException(409, CHANGED)
        start, end = body["validFrom"], body["validTo"]
        for parent in (left, right):
            if (start < parent.valid_from.isoformat() or
                    parent.valid_to and (not end or end > parent.valid_to.isoformat())):
                raise HTTPException(409, "关联有效期必须落在双方已批准的有效期内。")
        lspec, rspec = (json.loads(r.payload) for r in (left, right))
        pairs = body["pairs"]
        lids, rids = ({p[k] for p in pairs} for k in ("left", "right"))
        if len(lids) != len(pairs) or len(rids) != len(pairs):
            raise HTTPException(422, "关联键不可重复。")
        for pair in pairs:
            a, b = pair["left"], pair["right"]
            if (lspec["roles"].get(a) != pair["role"] or rspec["roles"].get(b) != pair["role"]
                    or self.fields[key][a].data_type.upper() != self.fields[target][b].data_type.upper()):
                raise HTTPException(422, "请核对关联字段类型和双方已确认的业务角色。")
        if kind == "join":
            if (body["cardinality"] == "unknown" or not rspec["unique"] or not set(rspec["keys"]) <= rids
                    or body["cardinality"] == "one_to_one" and
                    (not lspec["unique"] or not set(lspec["keys"]) <= lids)):
                raise HTTPException(422, "基数或完整唯一键尚未确认。")
            if not any(p["left"] == lspec["businessDate"] and p["right"] == rspec["businessDate"] for p in pairs):
                raise HTTPException(422, "同日关联须明确双方业务日期字段。")
        evidence = []
        if body.get("templateId"):
            ref = self.active.get(("template", key, target))
            if (kind != "join" or not ref or ref.id != body["templateId"] or not self.fresh(ref)
                    or json.loads(ref.payload)["pairs"] != pairs or start < ref.valid_from.isoformat()
                    or ref.valid_to and (not end or end > ref.valid_to.isoformat())):
                raise HTTPException(409, CHANGED)
            evidence = [ref.id, ref.fingerprint]
        if body.get("clauseId"):
            report = self.db.execute(self.clauses(key).where(ReportVersion.id == body["clauseId"])).one_or_none()
            if (kind != "join" or not report or not _mentions(report.join_contract, self.assets[target].table_name)
                    or start < report.valid_from.isoformat()
                    or report.valid_to and (not end or end > report.valid_to.isoformat())):
                raise HTTPException(409, CHANGED)
            evidence += [report.id, report.version, report.revision, report.join_contract, report.column_id,
                         report.report_code, report.item_code]
        return _stamp(body, left.id, left.fingerprint, right.id, right.fingerprint, evidence)

    def fresh(self, row):
        if row.id not in self.matches:
            try:
                self.matches[row.id] = self.signature(row.kind, json.loads(row.payload)) == row.fingerprint
            except (HTTPException, KeyError, TypeError, ValueError):
                self.matches[row.id] = False
        return self.matches[row.id]

    def view(self, row):
        if row is None:
            return None
        state = row.status
        if state in {"pending", "approved"} and not self.fresh(row):
            state = "stale"
        data = json.loads(row.payload) | dict(id=row.id, version=row.version, kind=row.kind, status=state)
        if self.ticket is None:
            data.update(authorId=row.author_id, reviewerId=row.reviewer_id, storedStatus=row.status,
                        withdrawnBy=row.withdrawn_by, createdAt=row.created_at.isoformat() + "Z",
                        decidedAt=row.decided_at.isoformat() + "Z" if row.decided_at else None)
        return data

    def joins(self, key):
        return [self.view(row) | dict(target=self.asset(row.target_id),
                                      targetContract=self.view(self.definition(row.target_id)))
                for row in self.active.values() if row.dataset_id == key and row.kind == "join" and self.fresh(row)]

    def ordered(self):
        ready = {r.dataset_id for r in self.active.values() if r.kind == "join" and self.fresh(r)}
        rows = [_summary(a) | dict(hasContract=bool(self.definition(key)), hasRelations=key in ready)
                for key, a in self.assets.items()]
        return sorted(rows, key=lambda r: (not r["hasRelations"], not r["hasContract"],
                                           r["datasetId"] != "demo-green", r["bizName"], r["datasetId"]))


def _mentions(clause, name):
    # Free text can nominate a named object only. Never infer equality or
    # cardinality from a written clause and never interpret a prohibition as a grant.
    return bool(clause and not re.search(r"禁止|不得|仅限|不允许|不能|不可|不应|不支持", clause)
                and re.search(r"(?<![a-zA-Z0-9_])" + re.escape(name) + r"(?![a-zA-Z0-9_])", clause, re.I))


def _candidates(catalog, key):
    left = catalog.definition(key)
    if not left:
        return []
    left_spec = json.loads(left.payload)
    clauses = catalog.db.execute(catalog.clauses(key)).all()
    suggestions = []
    for target, summary in catalog.assets.items():
        right = catalog.definition(target)
        if target == key or not right:
            continue
        right_spec = json.loads(right.payload)
        template = catalog.active.get(("template", key, target))
        source = None
        evidence = {}
        sources = [left, right]
        pairs = []
        if template and catalog.fresh(template):
            sources.append(template)
            evidence["templateId"] = template.id
            source = f"已审批模板 v{template.version} · " + json.loads(template.payload)["source"][:120]
            pairs = json.loads(template.payload)["pairs"]
        else:
            # Standard equality by itself never proves business equivalence.
            clause = next((v for v in clauses if _mentions(v.join_contract, summary.table_name)), None)
            if clause:
                sources.append(clause)
                evidence["clauseId"] = clause.id
                source = f"已发布条款 {clause.report_code}/{clause.item_code} v{clause.version}"[:160]
            same_topic = catalog.assets[key].catalog_code == summary.catalog_code
            dimension = right_spec["tableType"] == "dimension"
            if not (same_topic or dimension or clause):
                continue
            for rid in right_spec["keys"]:
                col = catalog.fields[target][rid]
                role = right_spec["roles"][rid]
                compatible = [f for f in catalog.fields[key].values()
                              if f.data_type.upper() == col.data_type.upper() and
                              left_spec["roles"].get(f.asset_id) == role and
                              ((f.standard_no and f.standard_no == col.standard_no) or
                               (dimension and f.column_name == col.column_name))]
                if len(compatible) == 1:
                    pairs.append(dict(left=compatible[0].asset_id, right=rid, role=role))
            if not source and pairs:
                source = "公共维表字段与业务角色候选" if dimension else "同主题标准编号与业务角色候选"
        if not source:
            continue
        start = max(s.valid_from for s in sources)
        end = min((s.valid_to for s in sources if s.valid_to is not None), default=None)
        if end and start >= end:
            continue
        current = catalog.active.get(("join", key, target))
        suggestions.append(dict(datasetId=key, targetId=target, pairs=pairs, direction="left_to_right",
                                cardinality="unknown", preserve="left", aggregateSide="left", nullPolicy="no_match",
                                timeAlignment="same_day", source=source, validFrom=start.isoformat(),
                                validTo=end.isoformat() if end else None, baseVersion=current.version if current else 0,
                                target=catalog.asset(target), targetContract=catalog.view(right), **evidence))
    return sorted(suggestions, key=lambda r: ("templateId" not in r, "clauseId" not in r, r["targetId"]))[:12]


def manage(db, actor_id, tenant, department, key=None, target=None):
    catalog = Catalog(db, tenant, [department], focus=key)
    assets = catalog.ordered()
    if not key and assets:
        key = assets[0]["datasetId"]
        if key not in catalog.fields:
            catalog = Catalog(db, tenant, [department], focus=key)
    history = []
    for row in catalog.rows:
        if row.dataset_id == key:
            entry = catalog.view(row)
            if row.target_id:
                entry.update(target=catalog.asset(row.target_id),
                             targetContract=catalog.view(catalog.definition(row.target_id)))
            history.append(entry)
    current = catalog.active.get(("dataset", key, ""))
    result = dict(enabled=True, actorId=actor_id, assets=assets,
                  asset=catalog.asset(key) if key else None, contract=catalog.view(current),
                  history=history, candidates=_candidates(catalog, key), relations=catalog.joins(key))
    if target:
        other = Catalog(db, tenant, [department], focus=target)
        result.update(target=other.asset(target), targetContract=other.view(other.definition(target)))
    return result


def submit(db, tenant, department, uid, spec, kind):
    catalog = Catalog(db, tenant, [department], focus=spec.datasetId)
    body = spec.model_dump(mode="json", exclude={"baseVersion"})
    if kind == "dataset":
        labels = [spec.source, spec.grain, *spec.roles.values()]
        for item in [body.get("inventory") or {}, *body["fieldInfo"].values()]:
            labels.extend(v for v in item.values() if isinstance(v, str))
            labels.extend(item.get("partitionValues", []))
        _safe_labels(labels)
    else:
        _safe_labels([spec.source, *(p.role for p in spec.pairs)])
    target = body.get("targetId", "")
    key = (kind, spec.datasetId, target)
    previous = catalog.active.get(key)
    versions = [r for r in catalog.rows if _key(r) == key]
    if spec.baseVersion != (previous.version if previous else 0) or any(r.status == "pending" for r in versions):
        raise HTTPException(409, "已有待复核申请或版本已变化，请刷新。")
    # Selecting a nominated source pins it, even if the client only submits its
    # display label. A manually entered alternative is a distinct human assertion.
    if kind == "join" and not body.get("templateId") and not body.get("clauseId"):
        match = next((r for r in _candidates(catalog, spec.datasetId)
                      if r["targetId"] == target and r["source"] == body["source"]), None)
        if match:
            body.update({k: match[k] for k in ("templateId", "clauseId") if k in match})
    fingerprint = catalog.signature(kind, body)
    row = Record(id=str(uuid4()), tenant_id=tenant, department_id=department, dataset_id=spec.datasetId,
                 target_id=target, kind=kind, version=1 + max((v.version for v in versions), default=0),
                 payload=_json(body), fingerprint=fingerprint, valid_from=spec.validFrom, valid_to=spec.validTo,
                 author_id=uid, created_at=auth_sessions.now(), status="pending")
    db.add(row)
    db.flush()
    return row


def decide(db, tenant, department, uid, ids, action):
    if len(ids) != len(set(ids)):
        raise HTTPException(422, "请勿重复选择同一个版本。")
    catalog = Catalog(db, tenant, [department])
    rows = [catalog.by_id.get(key) for key in ids]
    if any(r is None for r in rows):
        raise HTTPException(404, UNAVAILABLE)
    # Changing an input and publishing an old dependent in the same batch is
    # ambiguous. Require a fresh proposal after updating the input instead.
    if len({r.kind for r in rows}) > 1 or len({_key(r) for r in rows}) != len(ids):
        raise HTTPException(409, "同批次请选择同类且不重复的对象。")
    for row in rows:
        if action == "revoke":
            if row.status != "approved":
                raise HTTPException(409, CHANGED)
        else:
            if row.author_id == uid:
                raise HTTPException(403, "提交人不得复核自己的版本。")
            if row.status != "pending" or action == "approve" and not catalog.fresh(row):
                raise HTTPException(409, CHANGED)
    affected = [row.dataset_id for row in rows if row.kind == "dataset" and action in {"approve", "revoke"}]
    if affected:
        record(db, affected, "baseline")
    now = auth_sessions.now()
    for row in rows:
        if action == "revoke":
            row.status, row.withdrawn_by, row.withdrawn_at = "revoked", uid, now
        else:
            row.reviewer_id, row.decided_at = uid, now
            row.status = "approved" if action == "approve" else "rejected"
            if action == "approve":
                previous = catalog.active.get(_key(row))
                if previous:
                    previous.status = "superseded"
    if action in {"approve", "revoke"}:
        db.execute(update(KnowledgeEpoch).where(KnowledgeEpoch.id == 1)
                   .values(revision=KnowledgeEpoch.revision + 1))
    db.flush()
    if affected:
        record(db, affected, action, at=now)


def for_ticket(db, ticket, period, focus=None):
    require_enabled()
    if ticket.operation not in {"lineage", "association_plan"} or not {"lineage", "technical"} <= ticket.tools:
        raise HTTPException(403, UNAVAILABLE)
    return Catalog(db, ticket.tenant, ticket.departments, ticket=ticket, period=period, focus=focus)


def explore(db, ticket, dataset_id, period):
    catalog = for_ticket(db, ticket, period, dataset_id)
    allowed = list(catalog.assets)
    edge = TableLineage
    stmt = select(edge.src_asset_id, edge.dst_asset_id).where(
        edge.evidence == "CONFIRMED",
        or_(and_(edge.src_asset_id == dataset_id, edge.dst_asset_id.in_(allowed)),
            and_(edge.dst_asset_id == dataset_id, edge.src_asset_id.in_(allowed)))).distinct()
    lineage = []
    for src, dst in db.execute(stmt.order_by(edge.src_asset_id, edge.dst_asset_id)):
        outgoing = src == dataset_id
        neighbor = catalog.assets[dst if outgoing else src]
        lineage.append(_summary(neighbor) | dict(direction="downstream" if outgoing else "upstream", source="加工血缘"))
    return dict(asset=catalog.asset(dataset_id), contract=catalog.view(catalog.definition(dataset_id)),
                relations=catalog.joins(dataset_id), lineage=lineage)


def seed_demo(db):
    """Append only fixture declarations. Never touch an asset, prior version or business record."""
    if (access_policy.ENV not in {"development", "test"} or os.getenv("DATACONTROL_DESKTOP_FIXTURE") != "1"
            or db.get_bind().dialect.name != "sqlite"):
        raise RuntimeError("Metadata contract fixture requires isolated synthetic SQLite")
    if db.scalar(select(Record.id).limit(1)) is not None:
        return
    from backend.app.demo_detail import _tables
    verified = _tables(db)
    administrators = dict(db.execute(select(User.username, User.id).where(
        User.username.in_(["manager", "policy_checker"]), User.role == "SCOPED")).all())
    author, reviewer = administrators["manager"], administrators["policy_checker"]
    scope = ("a", "a1")
    dates = dict(validFrom=date(2026, 1, 1), validTo=date(2027, 1, 1))
    roles = {"stat_date": "统计日", "org_id": "报送机构", "client_region": "客户所在地",
             "currency": "币种", "green_class": "绿色项目类别", "taxonomy_version": "目录版本",
             "green_balance": "绿色贷款余额"}
    keys = list(roles)[:-1]
    by_key = {}

    def approved(spec, kind):
        row = submit(db, *scope, author, spec, kind)
        # These are explicitly pre-reviewed synthetic fixtures, not a runtime
        # automated approval path. Do not increment the previous catalog epoch.
        row.status, row.reviewer_id, row.decided_at = "approved", reviewer, auth_sessions.now()
        db.flush()

    for key, cycle, period in (("demo-green", "month", "月末"), ("demo-green-daily", "day", "日终"),
                               ("demo-green-quarterly", "quarter", "季末")):
        fields = by_key[key] = {c.column_name: c.asset_id for c in verified[key].columns}
        approved(DatasetSpec(
            datasetId=key, baseVersion=0, grain=period + " × 报送机构 × 客户所在地 × 币种 × 绿色项目类别 × 目录版本",
            keys=[fields[k] for k in keys], roles={fields[k]: role for k, role in roles.items()},
            unique=True, tableType="snapshot", partitionState="ordered", partitionKeys=[fields["stat_date"]],
            requiredPartition=True, businessDate=fields["stat_date"], snapshotCycle=cycle,
            fieldKinds={fields[k]: ("measure" if k == "green_balance" else "time" if k == "stat_date"
                                   else "dimension") for k in roles},
            dateFormats={fields["stat_date"]: "DATE"},
            distinctKeys=[fields["org_id"]], snapshotMeasures=[fields["green_balance"]],
            source="合成演示字典 · 绿色贷款 2026 年版，去重对象为报送机构", **dates), "dataset")
    for target, kind, evidence in (("demo-green-daily", "join", "合成演示核对规程 · 月末与日终同日核对"),
                                    ("demo-green-quarterly", "template", "示例 GREEN-Q01 · 季末同日对照")):
        approved(JoinSpec(datasetId="demo-green", targetId=target, baseVersion=0,
                          pairs=[Pair(left=by_key["demo-green"][k], right=by_key[target][k], role=roles[k])
                                 for k in keys],
                          cardinality="one_to_one", preserve="left", aggregateSide="left", nullPolicy="no_match",
                          timeAlignment="same_day", direction="left_to_right", source=evidence, **dates), kind)
