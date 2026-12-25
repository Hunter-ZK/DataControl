"""Run the desktop exercises against the normal scoped permissions and services."""
from uuid import uuid4

import pytest
import backend.app.db.metric_models  # noqa: F401
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from backend.app import demo_scenarios as demo
from backend.app.api import scoped_reports as reports
from backend.app.core import access_policy, guidance, report_service, work_queue
from backend.app.db.application_models import AuthSession
from backend.app.db.guidance_models import GuidanceRun
from backend.app.db.models import Base, User
from backend.app.db.report_models import ReportIssue, ReportVersion
from backend.app.demo_directory import seed_directory
from scripts import native_operations


@pytest.fixture(scope="module")
def profile(tmp_path_factory):
    with pytest.MonkeyPatch.context() as env:
        for flag in ("PILOT", "WORK", "GUIDANCE"):
            env.setenv("DATACONTROL_SCOPED_" + flag, "1")
        for feature in ("WORK", "GUIDANCE"):
            env.delenv(f"DATACONTROL_{feature}_COHORT", raising=False)
        path = tmp_path_factory.mktemp("demo") / "演练 资料.db"
        engine = create_engine(f"sqlite:///{path}")
        Base.metadata.create_all(engine)
        try:
            with sessionmaker(engine)() as db:
                seed_directory(db, "disabled-test-hash")
                counts = demo.seed_scenarios(db)
            engine.dispose()
            yield path, counts
        finally:
            engine.dispose()


@pytest.fixture
def factory(tmp_path, profile):
    # Keep workflow mutations isolated and prove drill state survives reopening.
    path = tmp_path / "drill.db"
    path.write_bytes(profile[0].read_bytes())
    engine = create_engine(f"sqlite:///{path}")
    try:
        yield sessionmaker(engine, expire_on_commit=False)
    finally:
        engine.dispose()


def test_governance_and_effective_dates(factory, profile, monkeypatch):
    counts = profile[1]
    assert (counts["reportItems"], counts["reportVersions"], counts["activeReports"]) == (20, 23, 15)
    assert counts["reportStates"] == {
        "PUBLISHED": 17, "SUPERSEDED": 1, "PENDING_REVIEW": 1, "APPROVED": 1,
        "DRAFT": 1, "REJECTED": 1, "WITHDRAWN": 1,
    }
    assert counts["reportIssues"] == {"OPEN": 1, "RESOLVED": 1}
    assert native_operations.run(factory)["status"] == "ok"
    with factory() as db:
        assert db.scalar(select(AuthSession).filter_by(revoked_at=None)) is None
        reader = db.scalars(select(User).filter_by(username="reader")).one()
        external = db.scalars(select(User).filter_by(username="external")).one()
        assert report_service.search(db, external, demo.NOV)["total"] == 0

        def lookup(term, day=demo.NOV):
            return report_service.search(db, reader, day, q=term)["data"]

        for term in counts["reportQueries"]:
            assert all(row["citation"] and row["status"] == "PUBLISHED" for row in lookup(term))
            assert len(lookup(term)) == (2 if term == "地区贷款余额" else 1)
        assert lookup("过渡期存款余额", demo.SEP) and not lookup("过渡期存款余额", "2026-10-01")
        assert not lookup("旧版结算余额") and not lookup("信用卡已用额度")
        assert lookup("逾期贷款余额")[0]["version"] == 2
        pair = {r["reportCode"]: r["itemId"] for r in lookup("地区贷款余额")}
        assert report_service.compare(db, reader, pair["M01"], pair["Q01"], demo.SEP)["comparable"]
        assert not report_service.compare(db, reader, pair["M01"], pair["Q01"], demo.NOV)["comparable"]
        with pytest.raises(RuntimeError, match="existing profile"):
            demo.seed_scenarios(db)
        monkeypatch.setattr(access_policy, "ENV", "staging")
        with pytest.raises(RuntimeError, match="private desktop"):
            demo.seed_scenarios(db)


def test_fixed_result_library(factory):
    from backend.app.demo_metrics import seed_metrics
    from backend.app.api import scoped_metrics as api
    from datetime import date

    with factory() as db:
        assert seed_metrics(db)["metrics"] == 28
        with demo._actors(db) as people:
            discovery = api.discovery(date(2026, 11, 30), people["reader"], db)["data"]
            assert discovery["total"] == 28 and discovery["withResults"] == 21
            assert len(discovery["systems"]) == 6 and not discovery["rankings"]
            result = api.browse(date(2026, 11, 30), people["reader"], db, q="ADS_GREEN_REPORT")
            assert result["total"] == 1
            green, = result["data"]
            assert green["code"] == "GREEN_BALANCE"
            assert green["references"][0]["position"] == "C06"
            assert green["dependents"][0]["code"] == "GREEN_SHARE"
            assert not green["underReview"]
        with pytest.raises(RuntimeError):
            seed_metrics(db)


def test_reader_can_continue_saved_drills(factory):
    with factory() as db, demo._actors(db) as people:
        reader = people["reader"]
        answers = {r.intent: guidance.render(db, reader, r.id) for r in db.scalars(select(GuidanceRun))}
        assert len(answers["lookup"]["choices"]) == 2
        assert answers["mapping"]["evidence"][0]["columnName"] == "green_balance"
        assert not answers["compare"]["comparable"]
        tasks = [work_queue.get(db, reader, row["id"]) for row in work_queue.list_tasks(db, reader)]
        assert sorted(t["status"] for t in tasks) == [
            "awaiting_input", "awaiting_review", "awaiting_review", "cancelled", "completed"]
        assert all(t["result"]["sqlExecuted"] is False for t in tasks if t["result"])
        diff = next(t["result"] for t in tasks if t["kind"] == "sql_diff")
        assert [d["stage"] for d in diff["differences"]] == ["行过滤", "聚合后过滤"]
        assert any("14" in step for step in diff["steps"])
        task = next(t for t in tasks if t["status"] == "awaiting_input")
        work_queue.decide(db, reader, task["id"], {
            "requestKey": str(uuid4()), "action": "revise", "version": task["version"],
            "fields": ["stat_date", "client_region", "mortgage_balance"]})
        assert work_queue.run_once(factory) == "awaiting_review"
        assert work_queue.get(db, reader, task["id"])["revision"] == 2

        # Publishing the pending revision invalidates only drafts tied to the old evidence.
        draft = db.scalars(select(ReportVersion).filter_by(status="PENDING_REVIEW")).one()
        approval = reports.Transition(action="approve", revision=draft.revision, note="主分类规则已经确认")
        reports.transition(draft.id, approval, people["reviewer"], db)
        publish = reports.Transition(action="publish", revision=draft.revision)
        reports.transition(draft.id, publish, people["publisher"], db)
        issue = db.scalars(select(ReportIssue).filter_by(status="OPEN")).one()
        closure = reports.Resolve(versionId=draft.id, revision=issue.revision, resolution="已明确重复分类处理规则")
        reports.close_case(issue.id, closure, people["publisher"], db)
        stale = [t for t in work_queue.list_tasks(db, reader) if t["status"] == "stale"]
        assert [t["datasetId"] for t in stale] == ["demo-green"]
        assert work_queue.get(db, reader, stale[0]["id"])["result"] is None
    assert native_operations.run(factory)["status"] == "ok"
