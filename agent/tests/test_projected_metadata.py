"""Artificial metadata only. No network, query execution or live grant."""
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256

import httpx
import pytest

from agent3.contracts.authz import AuthzContext
from agent3.metadata.datacontrol_http import PortalMetadataError, PortalMetadataProvider
from agent3.metadata.models import ColumnMetadata, TableMetadata, WordEvidence
from agent3.metadata.projection import (ApprovedCode, ApprovedRule, ApprovedTemplate, MetadataProjection,
    MetadataUnavailable, ProjectionProvider, RequestBinding)
from agent3.semantic.datacontrol import load_portal_semantics
from agent3.semantic.models import MetricDefinition
from agent3.semantic.registry import SemanticRegistry
from agent3.services.projected import ProjectedMetadata
from agent3.sql.validation.delivery import review_delivery


def binding():
    return RequestBinding("user:1", "tenant-a", "dept-a", "session-a", "run-a", "design",
        "v1", "k1", datetime.now(timezone.utc) + timedelta(minutes=2),
        frozenset({"context", "schema", "codes", "display", "copy"}))


TABLE = TableMetadata("dw.account", asset_id="T1", columns=(
    ColumnMetadata("opened_by", "string", asset_id="C1", cn_name="开户机构", code_table_no="ORG"),
    ColumnMetadata("managed_by", "string", asset_id="C2", cn_name="管户机构"),
    ColumnMetadata("dt", "string", asset_id="C3", cn_name="日期")))
OTHER = TableMetadata("dw.department", asset_id="T2", columns=(
    ColumnMetadata("org", "string", asset_id="C4", cn_name="机构"),))
SQL = "SELECT a.opened_by FROM dw.account a"
WORD = WordEvidence("W", "opened_by", "开户机构", "Opening office", ("开户网点",), "3")


def view(b, operation, **kwargs):
    return MetadataProjection(b, operation, approved=True, tables=(TABLE, OTHER), words=(WORD,), **kwargs)


def test_loading_30_metrics_reads_three_details_per_revision_in_original_order():
    calls = []
    def handler(request):
        calls.append(request.url.path)
        if request.url.path == "/metrics":
            return httpx.Response(200, json={"data":[{"metricCode": f"M{i}", "name": f"度量{i}",
                "aggregation":"sum", "measureColumn":"amount", "mandatoryFilters":[],
                "sourceDatasetId":f"DS{i % 3}"} for i in range(30)]})
        key = request.url.path.split("/")[-1]
        return httpx.Response(200, json={"data":{"tableName": "dw." + key, "assetId":key, "rowCount": 888}})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        provider = PortalMetadataProvider("http://portal", client=client)
        for i in (1, 2):
            rows = load_portal_semantics("http://portal", provider, client=client).all(AuthzContext.system())
            assert [(m.id, m.source_entity) for m in rows] == [(f"M{n}", f"dw.DS{n%3}") for n in range(30)]
            assert calls == ["/metrics", "/tables/DS0", "/tables/DS1", "/tables/DS2"] * i
        assert provider.get_table(AuthzContext.system(), "DS0").row_count_estimate is None


def test_no_legacy_fallback_and_vocabulary_revision():
    def handler(request):
        if request.url.path == "/word-roots":
            return httpx.Response(200, json={"data":[{"root":"opened_by", "assetId":"W", "cnName":"开户机构",
              "synonyms":"开户网点，开户行", "enFull":"Opening office", "status":"ACTIVE", "version":3},
              {"root":"other", "status":"ACTIVE"}]})
        return httpx.Response(200, json={"data": {}})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        provider = PortalMetadataProvider("http://portal", client=client)
        assert provider.word_evidence(AuthzContext.system()) == (replace(WORD, synonyms=("开户网点","开户行")),)
        for method in (provider.search_tables, provider.search_assets):
            with pytest.raises(PortalMetadataError):
                method(AuthzContext.system(), "query")
        auth = AuthzContext("user:1", attributes={"tenantId":"a"})
        for method, args in ((provider.search_tables, ("query",)), (provider.word_evidence, ()),
                             (SemanticRegistry(()).all, ())):
            with pytest.raises(PermissionError):
                method(auth, *args)


def test_legacy_canonical_metric_beats_alias_and_fuzzy_never_selects():
    metric = MetricDefinition("M1","开户机构","sum","n","dw.t")
    registry = SemanticRegistry((metric, replace(metric, id="M2", name="管户机构", aliases=("开户机构",))))
    assert registry.resolve(AuthzContext.system(), "开户机构") == metric
    assert registry.resolve(AuthzContext.system(), "开户") is None


def test_explicit_active_matching_delegation_both_sides_of_response():
    b = binding()
    with pytest.raises(MetadataUnavailable):
        ProjectionProvider().read(b, "context")
    for other in (replace(b, tenant=""), replace(b, principal="system"), replace(b, authorization_revision=""),
                  replace(b, expires_at=datetime.now(timezone.utc)), replace(b, operations=frozenset())):
        with pytest.raises(MetadataUnavailable):
            ProjectionProvider(view).read(other, "context")
    for read in (lambda x, op: view(replace(x, tenant="elsewhere"), op),
                 lambda x, op: replace(view(x, op), approved=False),
                 lambda x, op: replace(view(x, op), tables=(replace(TABLE, row_count_estimate=42),))):
        with pytest.raises(MetadataUnavailable):
            ProjectionProvider(read).read(b, "context")
    stream = iter((view(b, "context"), view(replace(b, authorization_revision="v2"), "context")))
    with pytest.raises(MetadataUnavailable) as err:
        ProjectedMetadata(ProjectionProvider(lambda *_: next(stream))).context(b, "开户机构")
    assert "开户机构" not in str(err.value)


def test_scoped_words_fields_and_paging_only_visible_ids():
    wide = replace(TABLE, columns=tuple(ColumnMetadata(f"a{i}", "string", asset_id=f"A{i}")
                                      for i in range(60)) + TABLE.columns)
    service = ProjectedMetadata(ProjectionProvider(lambda b, op: replace(view(b, op), tables=(wide,))))
    b = binding()
    ctx = service.context(b, "开户网点", confirmed=frozenset({"hidden"}))
    assert ctx["confirmed"]["assetIds"] == [] and "hidden" not in str(ctx)
    assert [r["assetId"] for r in ctx["candidates"]["assets"]] == ["C1"]
    page = service.fields(b, "T1", question="开户网点", required=frozenset({"C3"}))
    assert [c["asset_id"] for c in page["fields"][:2]] == ["C3", "C1"]
    second = service.fields(b, "T1", question="开户网点", required=frozenset({"C3"}), offset=page["nextOffset"])
    assert not set(c["asset_id"] for c in page["fields"]) & set(c["asset_id"] for c in second["fields"])
    assert service.fields(b, "T1", required=frozenset({"C4"}))["blockers"]
    assert service.fields(b, "T1", required=frozenset({"C1","C2"}), limit=1)["blockers"]


def test_code_exact_governance_and_period_required():
    b = binding()
    code = ApprovedCode(b.tenant, "C1", "opening", "ORG", "3", date(2026,1,1), date(2027,1,1),
                        "A", "模拟机构", True)
    def codes(row):
        service = ProjectedMetadata(ProjectionProvider(lambda b, op: view(b, op, codes=(row,))))
        return service.codes(b, "C1", role="opening", label="模拟机构", as_of=date(2026,2,1), version="3")
    assert codes(code)["matches"] == ["A"]
    for change in (dict(tenant="b"), dict(field_role="managed"), dict(field_id="other"),
                   dict(version="2"), dict(code_table_no="region"), dict(approved=False),
                   dict(valid_until=date(2026,2,1))):
        assert not codes(replace(code, **change))["matches"]


def test_rule_conflict_and_approved_template_scope():
    template = ApprovedTemplate("S","1","开户机构","design","maxcompute","2026-01-01",SQL,
        sha256(SQL.encode()).hexdigest(),frozenset({"T1"}),frozenset({"C1"}),sanitized=True,approved=True)
    rule = ApprovedRule("R","2","开户机构","制度","开户","需确认",frozenset({"C1"}),True)
    def context(ids, r=rule, t=template):
        return ProjectedMetadata(ProjectionProvider(lambda b,op:view(b,op,rules=(r,),templates=(t,)))).context(
            binding(), "开户机构", confirmed=frozenset(ids))
    candidate = context(["T1"])
    assert candidate["candidates"]["templates"] and SQL not in str(candidate)
    assert candidate["candidates"]["rules"] and not candidate["confirmed"]["rules"]
    result = context(["T1","C1"])
    assert result["references"][0]["sql"] == SQL and result["confirmed"]["rules"]
    assert not context(["T1","C1"],replace(rule,conflicts_with_definition=True))["references"]
    for change in (dict(approved=False), dict(purpose="other"), dict(sql_sha256="bad"), dict(sanitized=False),
                   dict(field_ids=frozenset({"C2"}))):
        assert SQL not in str(context(["T1","C1"],t=replace(template, **change)))


def test_static_receipt_covers_references_and_refreshes_for_copy():
    b = binding()
    def check(sql, read=view, op="display"):
        return review_delivery(ProjectionProvider(read), b, operation=op, sql=sql, dialect="maxcompute",
            metric_ids=frozenset(), confirmed_ids=frozenset({"T1","C1","C2","C3","T2","C4"}))
    for sql in (SQL, "SELECT a.opened_by as x FROM dw.account a ORDER BY x",
                "WITH x AS (SELECT opened_by FROM dw.account) SELECT x.opened_by FROM x"):
        receipt = check(sql)
        assert receipt and receipt.references == {"T1","C1"}
        assert receipt.sql_sha256 == sha256(sql.encode()).hexdigest()
        assert receipt.public_status()["executionAllowed"] is False
    for sql in ("SELECT * FROM dw.account", "SELECT a.* FROM dw.account a", "DELETE FROM dw.account",
                SQL+" WHERE a.unknown = 1", SQL+" ORDER BY a.unknown", SQL+" GROUP BY a.unknown",
                SQL+" JOIN dw.department d ON d.unknown=a.opened_by", SQL+"; "+SQL,
                SQL+" WHERE a.opened_by IN (SELECT unknown FROM dw.department)"):
        assert check(sql) is None, sql
    with pytest.raises(MetadataUnavailable):
        check(SQL, lambda x,op:view(replace(x,knowledge_revision="v2"),op), "copy")


def test_standard_template_discovery_only_returns_reviewed_summary():
    from agent3.metadata.in_memory import InMemoryMetadataProvider
    from agent3.services.core import Agent3Core

    class Examples(InMemoryMetadataProvider):
        def get_sql_examples(self, *args, **kwargs):
            valid = {"sqlCode":"S1", "version":1, "title":"字段说明", "authority":"reference_only",
                     "reviewStatus":"APPROVED","reviewedAt":"2026-01-01","status":"VALID",
                     "tables":[TABLE.full_name],"sqlText":SQL,"staticAnalysis":"source_metadata_checked"}
            return [valid, {**valid,"status":"INVALID"}, {**valid,"sanitized":False}]

    core = Agent3Core(metadata=Examples((TABLE,)),semantics=SemanticRegistry(()))
    authz = AuthzContext.system()
    items = core.search_verified_sql(authz,"字段")["items"]
    assert len(items) == 1 and items[0]["candidateOnly"] and SQL not in str(items)
    ctx = core.build_task_context(authz,"字段说明")
    assert ctx["exampleCandidates"] == items and not ctx["examples"]
