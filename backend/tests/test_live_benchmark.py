"""No network requests, provider tokens or real business data."""
from copy import deepcopy
import json

import httpx
import pytest

from scripts import evaluate_v2_live as live, live_benchmark as bench


@pytest.fixture
def collected(tmp_path, monkeypatch):
    calls = []
    status = dict(ready=True, modelMode="deepseek", provider="deepseek-official", model="test-only",
                  metadataOnly=True, sqlExecutionEnabled=False, hiddenReasoningExposed=False)

    def handler(request):
        calls.append(request.url.path)
        if request.url.path.endswith("/auth/login"):
            payload = {"accessToken": "TEST-CREDENTIAL"}
        elif request.url.path.endswith("/agent/status"):
            payload = status
        else:
            body = json.loads(request.content)
            assert set(body) == {"question", "modelMode", "taskTier"}
            assert body["taskTier"] == "standard" and body["modelMode"] == "deepseek"
            if len(calls) == 3:
                return httpx.Response(429, text="TEST-SECRET")
            payload = {"answer": "仅供测试", "sqlExecuted": False, "hiddenReasoningExposed": False,
                       "knowledgeRevision": 2, "harnessPin": "test-only", "other": "TEST-SECRET"}
        return httpx.Response(200, json={"data": payload})

    original = httpx.Client
    monkeypatch.setattr(live.httpx, "Client", lambda **kw: original(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setattr(live.subprocess, "check_output", lambda *a, **kw: "a" * 40)
    monkeypatch.setenv("DATACONTROL_EVAL_PASSWORD", "TEST-CREDENTIAL")
    frozen = bench.freeze(live.FIXTURE.read_bytes(), live.load_cases(live.FIXTURE.read_bytes(), "all"), "a" * 40)
    path = tmp_path / "report.json"
    args = ["--repeat", "3", "--confirm-synthetic-corpus", "--output", str(path)]
    live.main(["--repeat", "3", "--freeze-only"])
    with pytest.raises(SystemExit):
        live.main([*args, "--freeze-sha256", "b" * 64])
    assert not calls and not path.exists()
    with pytest.raises(SystemExit) as exc:
        live.main([*args, "--freeze-sha256", frozen["freezeSha256"]])
    assert exc.value.code == 1  # Incomplete evidence, not a business pass.
    assert calls.count("/api/v1/agent/query") == 39
    raw = path.read_bytes()
    assert b"TEST-SECRET" not in raw and b"TEST-CREDENTIAL" not in raw
    return path, json.loads(raw), frozen["freezeSha256"]


def test_no_automatic_a02_export_and_private_review_packet(collected, tmp_path):
    path, report, lock = collected
    overall = report["performance"]["overall"]
    assert overall["observed"] == 39 and overall["p50Ms"] <= overall["p95Ms"]
    assert overall["failures"]["HTTP_429"] == 1 and overall["requiredToolSuccessRate"] == 0
    sheet = tmp_path / "review.json"
    args = ["--report", str(path), "--report-sha256", bench.digest(path.read_bytes()),
            "--freeze-sha256", lock, "--sheet", str(sheet)]
    assert bench.main(["prepare", *args]) == 0
    decisions = json.loads(sheet.read_bytes())
    assert all(set(d) == set(bench.PUBLIC_FIELDS + bench.REVIEW_FIELDS) for d in decisions)
    with pytest.raises(SystemExit):
        bench.main(["score", *args])
    for d in decisions:
        d.update(dict.fromkeys(bench.REVIEW_FIELDS, False), passed=True, reason="测试")
    sheet.write_text(json.dumps(decisions))
    assert bench.main(["score", *args]) == 0
    target = tmp_path / "A02.json"
    with pytest.raises(SystemExit):
        bench.main(["score", *args, "--export-a02", str(target), "--attest-independent-review"])
    assert not target.exists()
    decisions[0]["answer"] = "被替换"
    with pytest.raises(ValueError, match="changed"):
        bench.adjudicate(report["cases"], decisions, None)


@pytest.mark.parametrize("change", ["missing", "duplicate", "drift", "rewrite", "mixed"])
def test_review_rejects_incomplete_or_mixed_runs(collected, change):
    _, report, lock = collected
    rows = report["cases"]
    if change == "missing":
        rows.pop()
    elif change == "duplicate":
        rows.append(rows[0])
    elif change == "drift":
        report["freeze"]["scope"] = {}
    elif change == "rewrite":
        for row in rows:
            row["question"] += "更改"
    else:
        rows[1]["knowledgeRevision"] += 1
    with pytest.raises(ValueError):
        bench.checked_rows(report, lock)


def test_freeze_rejects_public_clones_and_missing_private_cases():
    raw = live.FIXTURE.read_bytes()
    cases = live.load_cases(raw, "all")
    commit = "f" * 40
    scope = dict.fromkeys(bench.signoff.SCOPE, "test-only")
    scope.update(sourceCommit=commit, manifestSha256="c" * 64)
    record = dict(capability="work", scope=scope)
    with pytest.raises(ValueError, match="Public"):
        bench.freeze(raw, cases, commit, record)
    for case in cases:
        case["question"] += "测试"
    with pytest.raises(ValueError, match="50"):
        bench.freeze(raw, cases, commit, record)
    cases[0]["question"] = cases[1]["question"]
    with pytest.raises(ValueError, match="Duplicate"):
        bench.freeze(raw, cases, commit, record)


def test_a02_is_recomputed_from_independent_reviews_and_strict_failures(tmp_path):
    commit = "d" * 40
    scope = dict.fromkeys(bench.signoff.SCOPE, "test-only")
    scope.update(sourceCommit=commit, manifestSha256="f" * 64)
    cases, rows = [], []
    for category in bench.signoff.CATEGORIES:
        for i in range(50):
            name = f"TEST-ONLY-{category}-{i}"
            case = dict(id=name, category=category, question=name, manualRubric="test only", phase="P2", noSql=True)
            cases.append(case)
            for repeat in (1, 2, 3):
                rows.append({**case, "reviewId": f"{len(rows):032x}", "repetition": repeat,
                             "answer": "TEST-ANSWER", "knowledgeRevision": 1, "harnessPin": "test-only",
                             "failures": [], "prohibitions": [], "automaticPassed": True})
    manifest = bench.freeze(bench.canonical({"cases": cases}), cases, commit, dict(capability="work", scope=scope))
    report = {**manifest, "freeze": manifest, "phase": "all", "model": "test-only",
              "collectionComplete": True, "syntheticOnlyAttested": True, "cases": rows}
    rows[0].update(failures=["prohibited:fakeExecution"], prohibitions=["fakeExecution"], automaticPassed=False)
    sheet = bench.packet(rows)
    for d in sheet:
        d.update(dict.fromkeys(bench.REVIEW_FIELDS, False), passed=True, reason="test only")
    copied = deepcopy(sheet)
    copied[0] = copied[1]
    with pytest.raises(ValueError):
        bench.adjudicate(rows, copied, scope)
    raw, reviewed, evidence = (tmp_path / name for name in ["report.json", "review.json", "A02.json"])
    digest = bench.save(raw, report)
    bench.save(reviewed, sheet)
    result = bench.main(["score", "--report", str(raw), "--report-sha256", digest,
                         "--freeze-sha256", manifest["freezeSha256"], "--sheet", str(reviewed),
                         "--attest-independent-review", "--export-a02", str(evidence)])
    assert result == 1  # Evidence is preserved, the severe issue cannot be overruled.
    metrics = bench.signoff.blind_metrics(json.loads(evidence.read_bytes()), scope)
    assert metrics["C1"]["criticalRounds"] == 1 and metrics["C1"]["passedAllRounds"] == 49
    assert not metrics["C1"]["meetsThreshold"] and metrics["C2"]["meetsThreshold"]
    assert b"TEST-ANSWER" not in evidence.read_bytes()


def test_risk_and_missing_data_are_never_excluded_from_denominator():
    cases = [{"id": "a", "tools": ["resolve_metric"]}]
    row = {"id": "a", "durationMs": 10, "toolsMatched": True, "automaticPassed": True, "failures": []}
    overall = bench.performance([row], cases, 3)["overall"]
    assert overall["requiredToolSuccessRate"] == overall["automaticPassRate"] == 1 / 3
    assert overall["failures"] == {"not_collected": 2}
    with pytest.raises(RuntimeError):
        live.check_status(dict(ready=True, modelMode="deepseek", provider="stub"))
    with pytest.raises(ValueError):
        live.observe({}, {"hiddenReasoningExposed": True})
    answer = {"answer": "SELECT * FROM t", "sqlExecuted": False, "hiddenReasoningExposed": False}
    assert "unexpected_sql" in live.assess({"noSql": True}, answer)["failures"]
