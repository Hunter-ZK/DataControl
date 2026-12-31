"""Authorized fixed-report metric metadata. No connectivity to the underlying warehouse."""
from collections import defaultdict
from datetime import date
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import and_, case, delete, func, or_, select, tuple_
from sqlalchemy.orm import Session

from backend.app.core import auth_sessions, report_governance, report_service, scoped_permissions as permissions
from backend.app.core.metric_contract import MetricSpec
from backend.app.db.metric_models import (
    MetricDependency as Edge, MetricIdentity as Metric, MetricVersion as Version, ResultBinding as Binding,
)
from backend.app.db.models import Column, Dataset
from backend.app.db.organization_models import AssetScope, Department, OrganizationAudit
from backend.app.db.report_models import ReportItem, ReportVersion


def conflict(message):
    raise HTTPException(409, message)


def _intervals(*scope):
    """Effective dates are half-open. A later revision closes all older ones at
    its start date, even if it replaces a cancelled, later-dated schedule.
    Include withdrawn rows in this window so an older version never reappears.
    """
    return (select(Version.id, Version.metric_id, Version.valid_from,
                   func.min(Version.valid_from).over(partition_by=Version.metric_id,
                                                      order_by=Version.version.desc(), rows=(None, -1)).label("until"))
            .join(Metric, Metric.id == Version.metric_id)
            .where(Version.published_at.is_not(None), *scope).subquery())


def _timeline(tenant, departments, day):
    window = _intervals(Metric.tenant_id == tenant, Metric.department_id.in_(departments))
    return select(window.c.id, window.c.until).where(
        window.c.valid_from <= day, or_(window.c.until.is_(None), window.c.until > day)).cte("applicable_metric")


def approved():
    return and_(Version.status == "PUBLISHED", Version.reviewer_id.is_not(None), Version.publisher_id.is_not(None),
                Version.reviewer_id != Version.author_id, Version.publisher_id != Version.author_id,
                Version.publisher_id != Version.reviewer_id, func.length(func.trim(Version.review_note)) >= 10)


def _rows(tenant, departments, day):
    current = _timeline(tenant, departments, day)
    return (select(Metric, Version, current.c.until).select_from(Metric).join(Version, Version.metric_id == Metric.id)
            .join(current, current.c.id == Version.id).where(approved()))


def _field_stmt(tenant, department):
    return (select(Dataset, Column).join(AssetScope, Dataset.asset_id == AssetScope.dataset_id)
            .join(Column, Column.dataset_id == Dataset.asset_id)
            .where(Dataset.status == "ONLINE", Dataset.layer_code == "ADS", Dataset.owner_tenant_id == tenant,
                   AssetScope.tenant_id == tenant, AssetScope.department_id == department))


def visible_bindings(tenant, departments):
    """Use the same current, scoped ADS identity for search, counting and display."""
    return (
        select(Binding, Metric.department_id, Dataset.biz_name, Dataset.table_name, Column.column_name, Column.data_type)
        .select_from(Binding)
        .join(Version, Binding.version_id == Version.id).join(Metric, Version.metric_id == Metric.id)
        .join(AssetScope, and_(AssetScope.dataset_id == Binding.dataset_id, AssetScope.tenant_id == tenant,
                               AssetScope.department_id == Metric.department_id))
        .join(Dataset, and_(Dataset.asset_id == AssetScope.dataset_id, Dataset.owner_tenant_id == tenant,
                            Dataset.status == "ONLINE", Dataset.layer_code == "ADS",
                            Dataset.table_name == Binding.table_name))
        .join(Column, and_(Column.dataset_id == Dataset.asset_id, Column.asset_id == Binding.column_id,
                           Column.column_name == Binding.column_name, Column.data_type == Binding.field_type))
        .where(Metric.tenant_id == tenant, Metric.department_id.in_(departments)))


def _cell(position):
    import re
    match = re.fullmatch(r"([A-Z]+)0*([1-9][0-9]*)", position.upper())
    return (match[1], int(match[2])) if match else None


def _registered_forms(db, actor, departments):
    """Once a form is governed, any cell on it must resolve to a current reporting item."""
    return (select(ReportItem.department_id, func.lower(ReportItem.report_code))
            .join(ReportVersion, ReportVersion.item_id == ReportItem.id)
            .where(report_service.readable(db, actor, departments), ReportVersion.published_at.is_not(None))
            .distinct())


def _reports(db, actor, day, departments, forms):
    if not forms:
        return set(), {}
    codes = {code.lower() for code in forms}
    registered = set(db.execute(_registered_forms(db, actor, departments).where(
        func.lower(ReportItem.report_code).in_(codes))))
    if not registered:
        return registered, {}
    stmt = report_service._authorized_versions(db, actor, day, auth_sessions.now(), departments, None)
    if hasattr(departments, "fields"):
        stmt = stmt.where(ReportVersion.column_id.in_(departments.fields))
    stmt = stmt.subquery()
    rows = db.execute(select(ReportItem, ReportVersion)
                      .join(ReportVersion, ReportVersion.item_id == ReportItem.id)
                      .join(stmt, stmt.c.id == ReportVersion.id).where(func.lower(ReportItem.report_code).in_(codes)))
    refs = {}
    for item, version in rows:
        key = item.department_id, item.report_code.lower(), item.item_code.lower()
        # Older catalogs may contain two codes differing only by case. Do not pick one silently.
        refs[key] = None if key in refs else dict(
            itemId=item.id, versionId=version.id, reportCode=item.report_code, itemCode=item.item_code,
            formVersion=version.form_version, reportName=version.report_name, position=version.position,
            datasetId=version.dataset_id, unit=version.unit, geography=version.geography)
    report_governance.mark_disputes(db, [ref for ref in refs.values() if ref], day)
    return registered, refs


def _matches_report(spec, result, ref):
    # Reporting inputs and the ADS output can be different physical fields.
    return (ref is not None and _cell(ref["position"]) == _cell(result.position)
            and ref["formVersion"] == result.formVersion and ref["unit"] == spec.unit
            and ref["geography"] == spec.geography)


def _bound_reports(db, actor, spec, department):
    registered, refs = _reports(db, actor, spec.validFrom, [department], {r.formCode for r in spec.results})
    matches = {}
    for result in spec.results:
        form = department, result.formCode.lower()
        if form not in registered:
            continue
        ref = refs.get((*form, result.itemCode.lower()))
        if not _matches_report(spec, result, ref) or ref["underReview"]:
            conflict("请按指标生效日核对已登记的报送表项、表样位置、单位和地区归属。失效或待核定表项不可绑定。")
        matches[result.formCode, result.itemCode] = ref["versionId"]
    return matches


def _check_graph(db: Session, actor, identity, spec):
    if not spec.dependencies:
        return set()
    tenant, department = identity.tenant_id, identity.department_id
    inputs = list(db.execute(_rows(tenant, [department], spec.validFrom).where(Metric.code.in_(spec.dependencies))))
    if {m.code for m, _, _ in inputs} != set(spec.dependencies):
        conflict("依赖指标必须为同一部门、在生效日已有发布版本的指标。")
    # Verify all ancestors under the same policy used for reuse. A live version can
    # still have disputed reporting evidence or an ADS field which was reassigned.
    checked = _hydrate(db, actor, tenant, inputs, spec.validFrom, forbidden=identity.id)
    if any(item["underReview"] for item in checked):
        conflict("上游口径或结果已变化、失效或待核定，请先重新确认依赖指标。")
    return {v.id for _, v, _ in inputs}


def bind(db, actor, identity, row, spec: MetricSpec, *, verify=False):
    """Validate under the same tenant write lock on save, submission, review and publication."""
    dept, tenant = identity.department_id, identity.tenant_id
    if spec.code != identity.code:
        conflict("指标编码不可更改。")
    # No withdrawal timestamp on the metric itself. Only an audited cancellation
    # before the UTC effective day permits replacing a future schedule out of order.
    previous = _intervals(Version.metric_id == identity.id)
    cancellation = select(OrganizationAudit.id).where(
        OrganizationAudit.tenant_id == tenant, OrganizationAudit.object_id == Version.id,
        OrganizationAudit.action == "METRIC_WITHDRAW", OrganizationAudit.created_at >= Version.published_at,
        func.date(OrganizationAudit.created_at) < Version.valid_from).exists()
    blocked = (select(Version.id).join(previous, previous.c.id == Version.id)
               .where(previous.c.valid_from > spec.validFrom,
                      or_(previous.c.until.is_(None), previous.c.until > previous.c.valid_from),
                      or_(Version.status != "WITHDRAWN", ~cancellation)).limit(1))
    if db.scalar(blocked):
        conflict("不能倒插历史口径。请重新确认生效日。")
    parents = _check_graph(db, actor, identity, spec)
    fields = {(d.asset_id, c.asset_id): (d, c) for d, c in db.execute(
        _field_stmt(tenant, dept).where(Column.asset_id.in_([r.columnId for r in spec.results])))}
    if verify:
        # Re-read all approved inputs. Changes between authoring and review require a new draft.
        frozen = set(db.scalars(select(Edge.input_id).where(Edge.version_id == row.id)))
        if frozen != parents:
            conflict("依赖口径已换版，请退回编制人重新核对。")
    reports = _bound_reports(db, actor, spec, dept)
    coordinates = {r.coordinate for r in spec.results}
    if coordinates:
        # Include future reservations, but not a superseded, empty interval.
        periods = _intervals(Metric.tenant_id == tenant, Metric.department_id == dept)
        reserved = select(periods.c.id).where(
            or_(periods.c.until.is_(None), and_(periods.c.until > periods.c.valid_from,
                                                periods.c.until > spec.validFrom)))
        others = db.scalars(select(Binding).join(Version, Version.id == Binding.version_id)
                            .join(Metric, Metric.id == Version.metric_id)
                            .where(Metric.tenant_id == tenant, Metric.department_id == dept, Metric.id != identity.id,
                                   Version.status == "PUBLISHED",
                                   func.lower(Binding.form_code).in_({c[0] for c in coordinates}),
                                   Version.id.in_(reserved)))
        for other in others:
            cell = _cell(other.position)
            if cell and (other.form_code.casefold(), other.form_version.casefold(), *cell) in coordinates:
                conflict("同一表样的单元格已绑定其他指标，请核对行列或修订原指标。")
    targets = []
    for n, result in enumerate(spec.results):
        if (result.datasetId, result.columnId) not in fields:
            conflict("请选择本部门已授权且在用的 ADS 表与所属结果字段。")
        dataset, column = fields[result.datasetId, result.columnId]
        targets.append(dict(version_id=row.id, ordinal=n, dataset_id=dataset.asset_id, column_id=column.asset_id,
                            table_name=dataset.table_name, column_name=column.column_name, field_type=column.data_type,
                            form_code=result.formCode, form_version=result.formVersion, position=result.position,
                            frequency=result.frequency, grain=" × ".join(result.dimensions),
                            item_code=result.itemCode, report_version_id=reports.get((result.formCode, result.itemCode))))
    if verify:
        old = list(db.scalars(select(Binding).where(Binding.version_id == row.id).order_by(Binding.ordinal)))
        if len(targets) != len(old) or any(getattr(b, k) != v for b, tg in zip(old, targets) for k, v in tg.items()):
            conflict("报表版本、表名或字段已变化，请重新编制并确认。")
        return
    db.execute(delete(Binding).where(Binding.version_id == row.id))
    db.execute(delete(Edge).where(Edge.version_id == row.id))
    db.add_all([Edge(version_id=row.id, input_id=pid) for pid in parents])
    db.add_all([Binding(**tg) for tg in targets])
    row.name, row.topic, row.kind = spec.name, spec.topic, spec.kind
    row.system_code, row.behavior = spec.systemCode, spec.timeBehavior
    row.search_text = "\n".join((spec.definition, spec.formula, spec.filters, spec.unit, spec.geography,
                                 spec.sourceTitle, spec.sourceClause, spec.aggregation, spec.nullPolicy))
    row.spec, row.valid_from = spec.model_dump_json(), spec.validFrom


def draft(db, actor, member, department, spec, base):
    identity = db.scalar(select(Metric).where(Metric.tenant_id == member.tenant_id, Metric.department_id == department,
                                              func.lower(Metric.code) == spec.code.lower()))
    if identity:
        latest = db.scalar(select(Version).where(Version.metric_id == identity.id).order_by(Version.version.desc()))
        if not latest or latest.id != base or latest.status not in {"PUBLISHED", "WITHDRAWN"}:
            conflict("编号已占用或已有草稿，请从最新版本发起修订。")
        version = latest.version + 1
    else:
        if base:
            conflict("原指标不存在或编码已变化。")
        identity = Metric(id=str(uuid4()), tenant_id=member.tenant_id, department_id=department, code=spec.code)
        db.add(identity)
        db.flush()
        version = 1
    row = Version(id=str(uuid4()), metric_id=identity.id, author_id=actor.id, review_note="",
                  status="DRAFT", revision=1, version=version, name=spec.name, topic=spec.topic,
                  kind=spec.kind, spec=spec.model_dump_json(), valid_from=spec.validFrom)
    db.add(row)
    db.flush()
    bind(db, actor, identity, row, spec)
    return identity, row


def searchable_bindings(db, actor, tenant, allowed, day, scope=None):
    authorized = report_service._authorized_versions(db, actor, day, auth_sessions.now(), scope)
    if scope is not None:
        authorized = authorized.where(ReportVersion.column_id.in_(scope.fields))
    return (visible_bindings(tenant, allowed)
            .where(or_(Binding.report_version_id.in_(authorized.with_only_columns(ReportVersion.id)),
                       and_(Binding.report_version_id.is_(None),
                            tuple_(Metric.department_id, func.lower(Binding.form_code)).not_in(
                                _registered_forms(db, actor, None))))))


def _matches(item, terms):
    result_keys = ("formCode", "position", "itemCode", "formVersion", "tableName", "bizName", "columnName")
    fields = {
        "编码": item["code"], "名称": item["name"], "业务分类": item["systemName"] + " " + item["topic"],
        "定义与口径": " ".join(item[key] for key in ("definition", "filters", "formula", "geography", "unit",
                                               "aggregation", "nullPolicy")),
        "制度依据": item["sourceTitle"] + " " + item["sourceClause"],
        "结果定位": " ".join(r[key] or "" for r in item["results"] for key in result_keys),
        "结果粒度": " ".join(" × ".join(r["dimensions"]) for r in item["results"]),
    }
    return [key for key, value in fields.items() if any(term in value.lower() for term in terms)]


def _eligible_versions(db, actor, tenant, scope, day):
    # Filter the dependency closure before searching text, topics or counting.
    active = _rows(tenant, tuple(scope), day).with_only_columns(Version.id)
    visible = searchable_bindings(db, actor, tenant, tuple(scope), day, scope).where(
        Binding.column_id.in_(scope.fields), Binding.dataset_id.in_(scope.technical)
    ).with_only_columns(Binding.version_id, Binding.ordinal)
    missing = select(Binding.version_id).where(
        tuple_(Binding.version_id, Binding.ordinal).not_in(visible))
    eligible = set(db.scalars(active.where(Version.id.in_(select(Binding.version_id)),
                                          Version.id.not_in(missing))))
    parents = list(db.execute(select(Edge.version_id, Edge.input_id).where(Edge.version_id.in_(eligible))))
    while True:
        blocked = {vid for vid, pid in parents if vid in eligible and pid not in eligible}
        if not blocked:
            return eligible
        eligible -= blocked


def project(db, actor, member, day: date, *, q="", topic="", kind="", offset=0, limit=30,
            metric_id=None, dataset_id=None, column_id=None, report_id=None, system="", frequency="", behavior="", has_result="", agent_scope=None,
            days=None, sort="", usage=""):
    """Page visible identities first. Pull their fixed cells, references and dependencies in batches."""
    allowed = permissions.readable_departments(actor.id, member.tenant_id)
    if agent_scope is not None:
        allowed = tuple(agent_scope)
    source = _rows(member.tenant_id, allowed, day)
    eligible = None
    if agent_scope is not None:
        eligible = _eligible_versions(db, actor, member.tenant_id, agent_scope, day)
        source = source.where(Version.id.in_(eligible))
    if system:
        source = source.where(Version.system_code == system)
    if behavior:
        source = source.where(Version.behavior == behavior)
    # Detail and assessment only consume the one selected identity. The department
    # directory is needed for navigation on the list, never for those two paths.
    topics = [] if metric_id else list(db.scalars(
        source.with_only_columns(Version.topic).distinct().order_by(Version.topic)))
    if metric_id:
        source = source.where(Metric.id == metric_id)
    if topic:
        source = source.where(Version.topic == topic)
    if kind:
        source = source.where(Version.kind == kind)
    term = q.strip().lower()
    terms = list(dict.fromkeys(term.split()))
    if len(terms) > 8:
        raise HTTPException(422, "一次最多组合 8 个关键词。")
    ordering = []
    if dataset_id or column_id or report_id or frequency or has_result or terms:
        attached = searchable_bindings(db, actor, member.tenant_id, allowed, day, agent_scope)
        if dataset_id:
            attached = attached.where(Binding.dataset_id == dataset_id)
        if column_id:
            attached = attached.where(Binding.column_id == column_id)
        if report_id:
            attached = attached.where(Binding.report_version_id == report_id)
        if frequency:
            attached = attached.where(Binding.frequency == frequency)
        links = attached.with_only_columns(
            Binding.version_id, Binding.form_code, Binding.item_code, Binding.position, Binding.form_version,
            Binding.table_name, Binding.column_name, Binding.grain, Dataset.biz_name).cte("visible_cells")
        if dataset_id or column_id or report_id or frequency or has_result == "yes":
            source = source.where(Version.id.in_(select(links.c.version_id)))
        if has_result == "no":
            source = source.where(Version.id.not_in(select(links.c.version_id)))
        for word in terms:
            result_cols = [col for col in links.c if col.key != "version_id"]
            matched = select(links.c.version_id).where(or_(
                *(col.icontains(word, autoescape=True) for col in result_cols)))
            textcols = (Metric.code, Version.name, Version.topic, Version.system_code, Version.search_text)
            source = source.where(or_(*(col.icontains(word, autoescape=True) for col in textcols),
                                      Version.id.in_(matched)))
    if terms:
        ordering.append(case((or_(func.lower(Version.name) == term, func.lower(Metric.code) == term), 0),
                             (Version.name.icontains(term, autoescape=True), 1), else_=2))
    # Fetch one extra identity to detect the last page. Do not hydrate the sentinel.
    # Exact-code searches and single-identity reads need no second scan of grants,
    # dated report coordinates and approved versions for an identical count.
    if days:
        from backend.app.core import auth_sessions, metric_activity
        source = metric_activity.ordered(source, member.tenant_id, auth_sessions.now().date(), days, usage, sort)
    rows = list(db.execute(source.order_by(*ordering, Version.name, Metric.code, Metric.id)
                           .offset(offset).limit(limit + 1)))
    if len(rows) > limit or (offset and not rows):
        total = db.scalar(select(func.count()).select_from(source.subquery()))
        rows = rows[:limit]
    else:
        total = offset + len(rows)
    records = [r[:-2] for r in rows] if days else rows
    data = _hydrate(db, actor, member.tenant_id, records, day, eligible=eligible, scope=agent_scope)
    if days:
        activity = {r[0].id: (r[-2], r[-1]) for r in rows}
        for item in data:
            item["uses"], item["views"] = activity[item["id"]]
    if terms:
        for item in data:
            item["matchReasons"] = _matches(item, terms)
    return dict(code="OK", data=data, topics=topics, total=total, nextOffset=offset+limit if offset+limit < total else None)


def _hydrate(db, actor, tenant, rows, day, *, forbidden=None, eligible=None, scope=None):
    if not rows:
        return []
    deps = permissions.readable_departments(actor.id, tenant)
    if scope is not None:
        deps = tuple(scope)
    specs = {v.id: MetricSpec.model_validate_json(v.spec) for _, v, _ in rows}
    ids = set(specs)
    active = _rows(tenant, deps, day).with_only_columns(
        Version.id, Metric.id.label("identity"), Metric.code, Version.name)
    if eligible is not None:
        active = active.where(Version.id.in_(eligible))
    # Only traversed ancestors are materialized. A missing or superseded input blocks every dependent.
    children, parents = defaultdict(list), defaultdict(list)
    reasons = defaultdict(set)
    seen, pending = set(), ids
    while pending:
        seen.update(pending)
        targets = list(db.execute(select(Edge.version_id, Edge.input_id).where(Edge.version_id.in_(pending))))
        if not targets:
            break
        live = {x.id: x for x in db.execute(active.add_columns(Version.spec).where(
            Version.id.in_({edge.input_id for edge in targets})))}
        for vid, pid in targets:
            if pid in live:
                parent = live[pid]
                if parent.identity == forbidden:
                    conflict("依赖链回到了当前指标，不能形成循环。")
                if pid not in specs:
                    specs[pid] = MetricSpec.model_validate_json(parent.spec)
                parents[vid].append(dict(id=parent.identity, code=parent.code, name=parent.name))
                children[pid].append(vid)
            else:
                reasons[vid].add("依赖指标已换版或不可用，需重新审核。")
        pending = set(live) - seen
    reverse = defaultdict(list)
    if forbidden is None:
        for x in db.execute(active.add_columns(Edge.input_id).join(Edge, Version.id == Edge.version_id)
                            .where(Edge.input_id.in_(ids))):
            reverse[x.input_id].append(dict(id=x.identity, name=x.name, code=x.code))

    bindings = list(db.execute(visible_bindings(tenant, deps).where(Binding.version_id.in_(seen))))
    registered, refs = _reports(db, actor, day, scope, {b.form_code for b, *_ in bindings})
    attached, references = defaultdict(dict), defaultdict(dict)
    for b, dept, biz, table, column, _ in bindings:
        vid = b.version_id
        spec = specs[vid]
        if not 0 <= b.ordinal < len(spec.results):
            reasons[vid].add("结果绑定次序异常，请重新核对。")
            continue
        result = spec.results[b.ordinal]
        if (result.frequency, " × ".join(result.dimensions)) != (b.frequency, b.grain):
            reasons[vid].add("结果频率或统计维度与审核版本不一致。")
            continue
        if (result.datasetId, result.columnId, result.formCode, result.itemCode, result.formVersion, result.position) != (
                b.dataset_id, b.column_id, b.form_code, b.item_code, b.form_version, b.position):
            reasons[vid].add("结果字段或表样位置与审核版本不一致。")
            continue
        form = dept, b.form_code.lower()
        ref = refs.get((*form, b.item_code.lower()))
        if form in registered or b.report_version_id is not None:
            if not _matches_report(spec, result, ref) or b.report_version_id != ref["versionId"]:
                reasons[vid].add("报表已换版、撤回或关联已变化，请重新核对表样。")
                continue
            references[vid][ref["versionId"]] = ref
            if ref["underReview"]:
                reasons[vid].add("该统计期的报送依据正在核定，暂停复用。")
        attached[vid][b.ordinal] = dict(tableName=table, columnName=column, bizName=biz)

    # Check completeness for every ancestor before propagating blocked decisions.
    for vid, spec in specs.items():
        if len(attached[vid]) != len(spec.results):
            reasons[vid].add("部分原始绑定不可用，需重新确认后发布。")
        if {p["code"] for p in parents[vid]} != set(spec.dependencies):
            reasons[vid].add("依赖指标已换版或不可用，需重新审核。")
    blocked = {k for k, v in reasons.items() if v}
    while blocked:
        more = set()
        for vid in blocked:
            for child in children[vid]:
                if not reasons[child]:
                    more.add(child)
                reasons[child].add("上游口径存在未解决的变更或争议，暂停复用。")
        blocked = more
    output = []
    names = dict(db.execute(select(Department.id, Department.name).where(
        Department.tenant_id == tenant, Department.id.in_({m.department_id for m, _, _ in rows}))).all())
    for metric, row, until in rows:
        spec = specs[row.id].model_dump(mode="json")
        spec["systemCode"] = row.system_code
        frozen = spec.pop("results")
        results = [r | attached[row.id][i] for i, r in enumerate(frozen) if i in attached[row.id]]
        output.append(dict(**spec, id=metric.id, versionId=row.id, version=row.version, departmentId=metric.department_id,
                           systemName=row.system_code, departmentName=names.get(metric.department_id, ""), matchReasons=[],
                           validTo=until.isoformat() if until else None, results=results,
                           inputs=parents[row.id], dependents=reverse[row.id], references=list(references[row.id].values()),
                           underReview=bool(reasons[row.id]), blockedReasons=sorted(reasons[row.id])))
    return output
