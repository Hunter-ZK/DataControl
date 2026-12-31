"""Typed reference metadata and day-specific reads with live department checks."""
from datetime import datetime, timedelta, timezone
import json
import re
from typing import Literal, Self

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import and_, func, or_, select

from backend.app.core import auth_sessions, report_governance, report_service, scoped_permissions
from backend.app.core.agent_evidence import clean
from backend.app.core.metric_contract import Day
from backend.app.db.models import Column, Dataset
from backend.app.db.organization_models import AssetScope, Department
from backend.app.db.registry_models import ReferenceVersion as Version
from backend.app.db.report_models import ReportItem, ReportVersion

Kind = Literal["standards", "codes", "definitions"]
CODE = r"^[a-zA-Z0-9_\-\.\u4e00-\u9fff]{1,64}$"
ZONE = timezone(timedelta(hours=8))


class TextModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Entry(TextModel):
    parentValue: str | None = Field(default=None, min_length=1, max_length=64)
    value: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=160)


class Coordinate(TextModel):
    reportCode: str = Field(pattern=CODE)
    itemCode: str = Field(pattern=CODE)


class Clause(TextModel):
    number: str = Field(min_length=1, max_length=64)
    text: str = Field(min_length=1, max_length=4000)
    items: list[Coordinate] = Field(default_factory=list, max_length=100)


class ReferenceSpec(TextModel):
    kind: Kind
    code: str = Field(pattern=CODE)
    name: str = Field(min_length=1, max_length=200)
    domain: str = Field(min_length=1, max_length=128)
    source: str = Field(min_length=1, max_length=300)
    scope: str = Field(min_length=1, max_length=1000)
    definition: str = Field(min_length=1, max_length=4000)
    validFrom: Day
    validTo: Day | None = None
    retirement: bool = Field(default=False, strict=True)
    reason: str = Field(default="", max_length=1000)
    dataType: str = Field(default="", max_length=64)
    unit: str = Field(default="", max_length=32)
    codeTable: str = Field(default="", max_length=64)
    values: list[Entry] = Field(default_factory=list, max_length=20000)
    clauses: list[Clause] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def contract(self) -> Self:
        if self.validTo and self.validTo <= self.validFrom:
            raise ValueError("失效日须晚于生效日")
        if self.retirement and (not self.reason or self.validTo):
            raise ValueError("废止需说明原因，不能设置失效日")
        if self.kind == "standards":
            if not self.dataType or self.values or self.clauses:
                raise ValueError("标准需声明字段类型")
            if self.codeTable and not re.fullmatch(CODE, self.codeTable):
                raise ValueError("码表编号格式不正确")
        elif self.dataType or self.unit or self.codeTable:
            raise ValueError("只有标准可声明字段类型、单位与码表")
        if self.kind == "codes":
            if (not self.values or self.clauses or len(self.values) != len({v.value for v in self.values})
                    or any(re.search(r"[\r\n\t]", v.value + v.name) for v in self.values)):
                raise ValueError("码值需非空、唯一且不可跨行")
            parents = {v.value: v.parentValue for v in self.values}
            checked = set()
            for key in parents:
                path = set()
                while key is not None and key not in checked:
                    if key not in parents or key in path:
                        raise ValueError("父级码值必须存在且不能形成循环")
                    path.add(key)
                    key = parents[key]
                checked.update(path)
        if self.kind == "definitions":
            if not self.clauses or self.values or len({c.number for c in self.clauses}) != len(self.clauses):
                raise ValueError("请填写制度条款，条号不可重复")
            if sum(len(c.items) for c in self.clauses) > 300:
                raise ValueError("每版最多关联 300 个报表项")
            for clause in self.clauses:
                if len(clause.items) != len({(x.reportCode, x.itemCode) for x in clause.items}):
                    raise ValueError("同一条款内不可重复关联表项")
        return self


def assign(row, spec):
    data = spec.model_dump(mode="json")
    for item in data["values"]:
        if item.get("parentValue") is None:
            item.pop("parentValue", None)
    clean(data)
    row.name, row.domain = spec.name, spec.domain
    row.valid_from, row.valid_to, row.retirement = spec.validFrom, spec.validTo, spec.retirement
    row.spec = json.dumps(data, ensure_ascii=False)
    # Search the human metadata, not JSON property names, hidden workflow notes or technical IDs.
    row.search_text = "\n".join([
        spec.code, spec.name, spec.domain, spec.scope, spec.source, spec.definition,
        spec.dataType, spec.unit, spec.codeTable,
        *(v.value + "\n" + v.name for v in spec.values), *(c.number + "\n" + c.text for c in spec.clauses),
    ])


def now_day():
    return datetime.now(ZONE).date()


def identity(row):
    return and_(Version.tenant_id == row.tenant_id, Version.department_id == row.department_id,
                Version.kind == row.kind, Version.code == row.code)


def published(actor, tenant, kind, cutoff, department=None):
    """Readers may inspect earlier published snapshots, never workflow or reviewer data."""
    stmt = (select(Version, Department.name.label("department"))
            .join(Department, and_(Department.tenant_id == Version.tenant_id, Department.id == Version.department_id))
            .where(Version.tenant_id == tenant, Version.kind == kind,
                   Version.department_id.in_(scoped_permissions.readable_departments(actor.id, tenant)),
                   Version.status == "PUBLISHED", Version.published_at <= cutoff))
    return stmt.where(Version.department_id == department) if department else stmt


def effective(actor, tenant, kind, day, cutoff, department=None, *, include_inactive=False):
    # Rank the WHOLE history first. A newer retirement, expiry or rename cannot revive an old match.
    base = published(actor, tenant, kind, cutoff, department)
    rank = func.row_number().over(partition_by=(Version.department_id, Version.code),
                                  order_by=(Version.valid_from.desc(), Version.version.desc()))
    timeline = base.with_only_columns(Version.id, rank.label("rn")).where(Version.valid_from <= day).subquery()
    latest = base.join(timeline, Version.id == timeline.c.id).where(timeline.c.rn == 1)
    if include_inactive:
        return latest
    return latest.where(Version.retirement.is_(False), or_(Version.valid_to.is_(None), Version.valid_to > day))


def summary(row, department):
    return dict(id=row.id, kind=row.kind, departmentId=row.department_id, department=department, code=row.code,
                name=row.name, domain=row.domain, version=row.version, validFrom=row.valid_from,
                validTo=row.valid_to, retirement=row.retirement, publishedAt=row.published_at.isoformat() + "Z")


def values_now(db, actor, tenant, department, keys):
    if not keys:
        return {}
    day = now_day()
    stmt = effective(actor, tenant, "codes", day, auth_sessions.now(), department, include_inactive=True)
    values = {}
    for row, _ in db.execute(stmt.where(Version.code.in_(keys))):
        active = not row.retirement and (not row.valid_to or row.valid_to > day)
        values[row.code] = json.loads(row.spec)["values"] if active else []
    return values


def current_codes(db, actor, key, codes):
    """For the authorized dataset detail, replace synthetic fallbacks only in the owning department."""
    scope = db.scalar(select(AssetScope).join(Dataset, Dataset.asset_id == AssetScope.dataset_id).where(
        AssetScope.dataset_id == key, Dataset.status == "ONLINE", Dataset.owner_tenant_id == AssetScope.tenant_id,
        AssetScope.department_id.in_(scoped_permissions.readable_departments(actor.id, AssetScope.tenant_id))))
    if not scope:
        return {}
    ids = select(Column.code_table_no).distinct().where(Column.dataset_id == key, Column.code_table_no.is_not(None))
    keys = set(db.scalars(ids))
    result = {code: codes[code] for code in keys if code in codes}
    for code, values in values_now(db, actor, scope.tenant_id, scope.department_id, keys).items():
        result[code] = [(v["value"], v["name"]) for v in values]
    return result


def reports(db, actor, department, spec, day, cutoff, *, verify=False):
    """Join at the stable form/item coordinate and select the authorized version on the requested day."""
    wanted = {(i["reportCode"], i["itemCode"]) for c in spec["clauses"] for i in c["items"]}
    if not wanted:
        return []
    v, i = ReportVersion, ReportItem
    stmt = report_service._authorized_versions(db, actor, day, cutoff, (department,))
    stmt = (stmt.with_only_columns(i.id, v.id.label("version_id"), i.report_code, i.item_code, v.name,
                                   v.topic, v.position, v.version, v.source_title, v.source_clause, v.dataset_id)
            .where(i.report_code.in_({key[0] for key in wanted})))
    found = {(r.report_code, r.item_code): r for r in db.execute(stmt)}
    if verify and wanted - found.keys():
        raise HTTPException(409, "本部门的关联表项在生效日不可用，请核对报表编号、表项编码与权限。")
    linked = []
    for clause in spec["clauses"]:
        for coordinate in clause["items"]:
            row = found.get((coordinate["reportCode"], coordinate["itemCode"]))
            if row:
                linked.append(dict(number=clause["number"], itemId=row.id, versionId=row.version_id,
                                   datasetId=row.dataset_id, name=row.name, topic=row.topic, version=row.version,
                                   position=row.position, reportCode=row.report_code, itemCode=row.item_code,
                                   citationMatches=(row.source_title in (spec["name"], spec["source"])
                                                    and row.source_clause.strip() in (
                                                        clause["text"], clause["number"] + " " + clause["text"]))))
    return linked


def check_contract(db, actor, row):
    if row.retirement:
        return
    spec = json.loads(row.spec)
    if row.kind == "definitions":
        links = reports(db, actor, row.department_id, spec, row.valid_from, auth_sessions.now(), verify=True)
        report_governance.mark_disputes(db, links, row.valid_from)
        for link in links:
            report_service.require_reference(link)
    elif spec["codeTable"]:
        stmt = effective(actor, row.tenant_id, "codes", row.valid_from, auth_sessions.now(), row.department_id)
        if not db.scalar(stmt.where(Version.code == spec["codeTable"])):
            raise HTTPException(409, "关联码表在标准生效日没有本部门已发布的有效版本。")


def mismatches(column, spec):
    checks = (("类型", "dataType", column.data_type), ("单位", "unit", column.unit),
              ("码表", "codeTable", column.code_table_no))
    result = []
    for label, key, actual in checks:
        expected = spec[key]
        if not expected:
            continue
        observed = (actual or "").strip()
        if key == "dataType":
            same = re.sub(r"\s+", "", observed).upper() == re.sub(r"\s+", "", expected).upper()
        else:
            same = observed == expected
        if not same:
            result.append(dict(attribute=label, expected=expected, actual=observed))
    return result
