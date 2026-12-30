"""In-memory/temporary verifier fixtures only. No live test, real approvals or actual rollout."""
from copy import deepcopy
from datetime import UTC, datetime, timedelta
import hashlib
import json

import pytest

from backend.tests.test_native_offline_layout import make_candidate
from scripts import native_readiness as gate, portal_evidence as evidence


def _digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def _stamp(days):
    return (datetime.now(UTC) + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _search():
    rows = []
    for n in range(200):
        kind = ("canonical", "single", "multi")[n % 3]
        targets = ["a", "b"] if kind == "multi" else ["a"]
        rows.append({"questionSha256": _digest(f"TEST-ONLY-{n}"), "kind": kind, "expected": targets,
                     "returned": list(targets)})
    return {"visible": 100, "restricted": 20, "missedVisible": 0, "unauthorized": 0, "questions": rows}


def _usability():
    return {"retry503": True, "revocationCleared": True, "noFalsePrompts": True,
            "sessions": [{"participant": str(n), "department": ["dept-A", "dept-B"][n % 2],
                          "order": "new-first" if n % 2 else "old-first", "oldTask": "a", "newTask": "b",
                          "equivalent": True, "oldSeconds": 100, "newSeconds": 70, "independent": n > 0,
                          "region": True, "period": True, "source": True} for n in range(10)]}


def _capacity(mixed):
    def sample(name, count, jobs):
        return {"runId": name, "planned": count, "sent": count, "missed": 0, "errors": 0, "wrongEmpty": 0,
                "queueMs": 40, "pageP95Ms": 2500, "approvalMs": 2000, "publicationMs": 60000,
                "tasks": jobs, "taskP95Ms": {"ack": 1000, "firstAnswer": 8000, "claim": 30000} if jobs else {},
                "responses": {k: {"count": count * w // 10, "p95Ms": 990 if jobs else 900, "p99Ms": 2000}
                              for k, w in evidence.ROUTES.items()}}

    runs = []
    for scenario, (rate, seconds) in evidence.SCENARIOS.items():
        if not mixed and scenario == "slowModel":
            continue
        for i in range(1, 2 if scenario == "endurance" else 4):
            name = f"TEST-ONLY-{scenario}-{i}"
            actions = rate * seconds
            jobs = seconds // 60 + (3 if scenario == "burst" else 0)
            runs.append({"scenario": scenario, "round": i, "sessions": 200, "warmupSeconds": 600,
                         "seconds": seconds, "rate": rate, "control": sample(name, actions, 0),
                         "mixed": sample(name + "-mix", actions, jobs) if mixed else None,
                         "nodeExited": scenario == "nodeExit", "recoverySeconds": 300 if scenario == "burst" else None})
    return {"serviceHosts": ["s1", "s2"], "loadHost": "s3", "runs": runs}


def _recovery():
    names = sorted(evidence.SCHEMA_TABLES)
    assert len(names) == 71
    assert {"biz_metadata_correction", "biz_reference_version", "biz_metric_case", "biz_inventory_point"} <= set(names)
    tables = {name: _digest(name) for name in names}
    return dict(sourceHost="s1", targetHost="s2", recoverySeconds=1800, lostSeconds=300,
                sourceTables=tables, targetTables=tables.copy(), postBackupApprovals=["a"], replayedApprovals=["a"],
                postBackupRevocations=["r"], replayedRevocations=["r"], auditMismatch=0, oldSessionDenied=True,
                independentCluster=True, alerted=True, failedOver=True)


def _intake(tmp_path, monkeypatch, *, mixed=True, modify=lambda *_: None):
    c = make_candidate(tmp_path, monkeypatch)
    gate.layout.verify(c.candidate, c.destination, digest=c.digest, commit=c.commit, target=c.target, install=True)
    (tmp_path / "evidence").mkdir()
    scope = {"sourceCommit": c.commit, "target": c.target, "manifestSha256": c.digest, "departmentId": "dept-A",
             "configVersion": "frozen-version", "dataSnapshot": "synthetic"}
    profile = {**gate.RUNTIME, "operator": "svc-A", "tenantId": "unit-A", "departmentIds": ["dept-A"],
               "portalOrigin": "https://portal.example.invalid", "adminOrigin": "https://admin.example.invalid",
               "adminNetwork": "10.10.5.0/24", "hostIds": ["s1", "s2"], "expiresAt": _stamp(1),
               "schemaVersion": 1, "scope": scope.copy()}

    def put(filename, value):
        raw = json.dumps(value)
        (tmp_path / filename).write_text(raw, encoding="utf8")
        return _digest(raw)

    def raw(name):
        path = "evidence/" + name + ".raw"
        return path, put(path, "TEST-ONLY-" + name)

    modify("runtime", profile)
    runtime = put("runtime.json", profile)
    record = gate.ns.template("portal")
    record["scope"] = scope.copy()
    observations = {key: dict.fromkeys(fields, True) for key, fields in evidence.FLAGS.items()}
    observations["P01"].update(hosts=["s1", "s2"])
    observations["P03"].update(logins60s=50, logins300s=200, falseLimits=0)
    observations["P04"].update(units={"unit-A": ["dept-A", "dept-B"], "two": ["c", "d"]}, unauthorizedReads=0)
    observations.update(P05=_search(), P07=_usability(), P08=_capacity(mixed), P10=_recovery())
    for key, entry in record["checks"].items():
        path, checksum = raw(key)
        data = {"schemaVersion": 1, "scope": scope.copy(), "check": key, "tenantId": "unit-A",
                "runtimeSha256": runtime, "executor": "observer", "completedAt": _stamp(-4),
                "rawFile": path, "rawSha256": checksum, "observations": observations[key]}
        modify(key, data)
        entry.update(status="passed", reviewer="reviewer-1", reviewedAt=_stamp(-3), expiresAt=_stamp(1),
                     evidenceSha256=put(entry["evidenceFile"], data))
    receipt, checksum = raw("approval")
    exception, waiver = (None, None) if mixed else raw("portal-exception")
    permit = dict(schemaVersion=1, scope=scope.copy(), operator="svc-A", tenantId="unit-A",
                  signers={"platform": "a", "security": "b", "business": "c"}, reviewers=["reviewer-1"],
                  recordSha256=put("record.json", record), runtimeSha256=runtime, approvedAt=_stamp(-1),
                  expiresAt=_stamp(1), decision="approve-one-department-portal-review",
                  receiptFile=receipt, receiptSha256=checksum, workload="mixed" if mixed else "portal-only-exception",
                  exceptionFile=exception, exceptionSha256=waiver)
    modify("approval", permit)
    return dict(approval=tmp_path / "approval.json", approval_sha256=put("approval.json", permit),
                record=tmp_path / "record.json", runtime=tmp_path / "runtime.json", artifacts=c.candidate,
                installed=c.destination, operator="svc-A", tenant="unit-A", department="dept-A")


@pytest.mark.parametrize("mixed", (True, False))
def test_offline_intake_cannot_promote_service(tmp_path, monkeypatch, mixed):
    params = _intake(tmp_path, monkeypatch, mixed=mixed)
    report = gate.verify(**params)
    assert report["offlineChecksPassed"] is True
    assert all(report[key] is False for key in gate.LIMITS)
    assert report["summary"]["P08"]["observations"] == (26 if mixed else 10)
    for key, bad in (("operator", "other"), ("tenant", "wrong"), ("department", "other"),
                     ("approval_sha256", "0" * 64)):
        with pytest.raises(ValueError):
            gate.verify(**{**params, key: bad})
    if not mixed:
        (tmp_path / "evidence/portal-exception.raw").unlink()
        with pytest.raises(OSError):
            gate.verify(**params)
    else:
        (params["installed"] / "alembic.ini").write_bytes(b"changed")
        with pytest.raises(ValueError):
            gate.verify(**params)


@pytest.mark.parametrize(("section", "bad"), [
    ("runtime", {"schema": "20261224_0027"}), ("runtime", {"adminNetwork": "0.0.0.0/0"}),
    ("runtime", {"adminOrigin": "https://portal.example.invalid"}), ("runtime", {"testCredentials": True}),
    ("runtime", {"demoAccounts": False}), ("runtime", {"separateSessionAudiences": False}),
    ("runtime", {"stopped": True}), ("runtime", {"expiresAt": _stamp(-1)}),
    ("runtime", {"departmentIds": ["dept-A", "dept-B"]}), ("runtime", {"agentEnabled": True}),
    ("approval", {"decision": "pending"}), ("approval", {"expiresAt": _stamp(-1)}),
    ("approval", {"signers": {"platform": "a", "security": "A", "business": "c"}}),
    ("approval", {"reviewers": ["svc-A", "reviewer-1"]}), ("P07", {"executor": "reviewer-1"}),
    ("P03", {"runtimeSha256": "0"*64}), ("P04", {"check": "P05"}), ("P11", {"completedAt": _stamp(1)}),
])
def test_refuse_wrong_profile_or_independence_even_after_refreezing(tmp_path, monkeypatch, section, bad):
    params = _intake(tmp_path, monkeypatch, modify=lambda key, row: row.update(bad) if key == section else None)
    with pytest.raises(ValueError):
        gate.verify(**params)


@pytest.mark.parametrize(("section", "bad"), [
    ("P01", {"hosts": ["s1", "s1"]}), ("P02", {"concurrentPublishing": False}),
    ("P03", {"logins300s": 199}), ("P04", {"unauthorizedReads": 1}),
    ("P04", {"units": {"wrong": ["dept-A", "dept-B"], "b": ["c", "d"]}}), ("P05", {"restricted": 19}),
    ("P06", {"historicalFeedback": False}), ("P07", {"retry503": False}), ("P08", {"loadHost": "s2"}),
    ("P09", {"trafficStopTested": False}), ("P10", {"targetHost": "s1"}), ("P11", {"licenses": False}),
])
def test_rechecks_passed_claims(tmp_path, monkeypatch, section, bad):
    def change(key, row):
        if key == section:
            row["observations"].update(bad)

    with pytest.raises(ValueError, match=section):
        gate.verify(**_intake(tmp_path, monkeypatch, modify=change))


def test_recompute_p05_p07():
    for duplicate, incorrect in ((False, True), (True, False), (False, False)):
        data = _search()
        if duplicate:
            data["questions"][0] = data["questions"][1]
        elif incorrect:
            data["questions"][0]["returned"] = ["wrong", "a"]
        else:
            for item in data["questions"]:
                if item["kind"] == "multi":
                    item["returned"] = ["a"]
        with pytest.raises(ValueError):
            evidence.search_metrics(data)
    data = _usability()
    data["sessions"][2]["source"] = False
    with pytest.raises(ValueError):
        evidence.usability(data)
    data = _usability()
    data["sessions"][2]["participant"] = "0"
    with pytest.raises(ValueError):
        evidence.usability(data)


def test_load_counts_percentiles_and_recovery_are_enforced():
    full = _capacity(True)

    def check(rows):
        return evidence.capacity(rows, servers={"s1", "s2"}, mixed=True)

    for key, value in (("missed", 1), ("wrongEmpty", 1), ("errors", 1), ("tasks", 1), ("sent", 0)):
        rows = deepcopy(full)
        rows["runs"][0]["mixed"][key] = value
        with pytest.raises(ValueError):
            check(rows)
    for key, value in (("count", 1), ("p95Ms", 991), ("p99Ms", 2001), ("p95Ms", float("nan"))):
        rows = deepcopy(full)
        rows["runs"][0]["mixed"]["responses"]["table"][key] = value
        with pytest.raises(ValueError):
            check(rows)
    for key, value in (("nodeExited", False), ("seconds", 15), ("warmupSeconds", 0), ("sessions", 100)):
        rows = deepcopy(full)
        next(row for row in rows["runs"] if row["scenario"] == "nodeExit")[key] = value
        with pytest.raises(ValueError):
            check(rows)
    with pytest.raises(ValueError):
        check({**full, "runs": full["runs"][:-1]})
    for key, value in (("lostSeconds", 301), ("recoverySeconds", 1801), ("replayedRevocations", []),
                       ("independentCluster", False), ("oldSessionDenied", False), ("targetTables", {})):
        with pytest.raises(ValueError):
            evidence.recovery({**_recovery(), key: value})


def test_missing_approval_returns_denial_without_logging_operator(tmp_path, capsys):
    args = ["verify"]
    for key in ("approval", "approval-sha256", "runtime", "record", "artifacts", "installed",
                "operator", "tenant", "department"):
        args.extend(["--" + key, str(tmp_path / "private-fixture")])
    assert gate.main(args) != 0
    output = capsys.readouterr().out
    assert "private-fixture" not in output
    assert json.loads(output)["runtimeEnabled"] is False


def test_templates_are_incomplete_and_never_overwrite(tmp_path, capsys):
    folder = tmp_path / "records"
    assert gate.main(["template", str(folder)]) == 0
    assert json.loads(capsys.readouterr().out)["offlineChecksPassed"] is False
    assert len(list((folder / "evidence").glob("*.json"))) == 11
    assert json.loads((folder / "approval.json").read_text())["decision"] == "pending"
    assert json.loads((folder / "runtime.json").read_text())["testCredentials"] is None
    (folder / "runtime.json").write_text("preserve", encoding="utf8")
    assert gate.main(["template", str(folder)]) != 0
    assert (folder / "runtime.json").read_text() == "preserve"
