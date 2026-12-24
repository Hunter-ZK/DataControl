"""Test-only temporary evidence. No release data, model outputs or human attestations."""
from datetime import UTC, datetime, timedelta
import hashlib
import json
from pathlib import Path

import pytest

from scripts import native_signoff as signoff, release_manifest


def stamp(days):
    return (datetime.now(UTC) + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def artificial_assessment(scope):
    questions = []
    for category in signoff.CATEGORIES:
        for number in range(50):
            key = f"TEST-ONLY-{category}-{number}"
            questions.append({
                "category": category, "questionId": key,
                "questionSha256": hashlib.sha256(key.encode()).hexdigest(),
                "rounds": [{"round": i, "passed": number < 45 or i != 2,
                            "critical": False, "unauthorized": False,
                            "fabricatedValue": False, "fakeExecution": False} for i in (1, 2, 3)],
            })
    return {"schemaVersion": 1, "scope": scope.copy(), "questions": questions}


@pytest.fixture
def candidate(tmp_path):
    root, evidence = tmp_path / "artifacts", tmp_path / "evidence"
    (root / "frontend").mkdir(parents=True)
    (root / "frontend" / "index.html").write_bytes(b"test only")
    evidence.mkdir()
    manifest = release_manifest.create(root, "a" * 40, "linux-x86_64-py3.14")
    scope = {"sourceCommit": "a" * 40, "target": "linux-x86_64-py3.14",
             "departmentId": "test-only", "manifestSha256": manifest["manifestSha256"],
             "configVersion": "test-configuration", "dataSnapshot": "test-snapshot"}

    def new(capability="portal"):
        data = signoff.template(capability)
        data["scope"] = scope.copy()
        for key, entry in data["checks"].items():
            path = tmp_path / entry["evidenceFile"]
            raw = json.dumps(artificial_assessment(scope)) if key == "A02" else "Test record for " + key
            path.write_bytes(raw.encode())
            entry.update(status="passed", reviewedAt=stamp(-1), expiresAt=stamp(1),
                         reviewer="unit-test", evidenceSha256=release_manifest.digest(path))
        args = dict(record=tmp_path / "record.json", artifacts=root, scope=scope.copy(),
                    reviewers=["unit-test"], capability=capability)
        return data, args

    return new


def freeze(data, args):
    record = args["record"]
    record.write_text(json.dumps(data), encoding="utf-8")
    return dict(args, record_sha256=release_manifest.digest(record))


@pytest.mark.parametrize(("capability", "groups", "count"), [
    ("portal", "P", 11), ("guidance", "PA", 15), ("work", "PAW", 17),
    ("synthetic", "S", 2), ("agent-synthetic", "PAWS", 19),
])
def test_scope_requirements_and_no_approval(candidate, capability, groups, count):
    pending = signoff.template(capability)
    assert {entry["status"] for entry in pending["checks"].values()} == {"pending"}
    data, args = candidate(capability)
    result = signoff.verify(**freeze(data, args))
    assert result["recordsComplete"] is True
    assert len(result["requiredChecks"]) == count
    assert {item[0] for item in result["requiredChecks"]} == set(groups)
    assert result["signatureVerified"] is False and result["productionApproved"] is False
    if "A" in groups:
        assert len(result["blindMetrics"]) == 5
        assert result["blindMetrics"]["C5"]["passRate"] == 0.9


@pytest.mark.parametrize("field", signoff.SCOPE)
def test_record_bound_to_external_scope(candidate, field):
    data, args = candidate()
    data["scope"][field] = "changed"
    with pytest.raises(ValueError, match="Unexpected candidate"):
        signoff.verify(**freeze(data, args))


@pytest.mark.parametrize("mode", ("absent", "extra", "promote", "change-capability"))
def test_partial_or_expanded_claims_refused(candidate, mode):
    data, args = candidate()
    if mode == "absent":
        del data["checks"]["P11"]
    elif mode == "extra":
        data["checks"]["W01"] = data["checks"]["P01"]
    elif mode == "promote":
        data["productionApproved"] = True
    else:
        data["capability"] = "guidance"
    with pytest.raises(ValueError):
        signoff.verify(**freeze(data, args))


def test_duplicate_keys_and_untrusted_digests(candidate):
    data, args = candidate()
    frozen = freeze(data, args)
    path = args["record"]
    path.write_text('{"capability":"portal",' + path.read_text()[1:])
    with pytest.raises(ValueError, match="digest"):
        signoff.verify(**frozen)
    frozen["record_sha256"] = release_manifest.digest(path)
    with pytest.raises(ValueError, match="Duplicate"):
        signoff.verify(**frozen)
    args["scope"]["manifestSha256"] = data["scope"]["manifestSha256"] = "0" * 64
    with pytest.raises(ValueError, match="Manifest digest"):
        signoff.verify(**freeze(data, args))


def test_rechecks_candidate_inventory_and_target(candidate):
    data, args = candidate()
    (args["artifacts"] / "frontend" / "index.html").write_bytes(b"changed")
    with pytest.raises(ValueError, match="differ"):
        signoff.verify(**freeze(data, args))
    args["scope"]["target"] = data["scope"]["target"] = "linux-aarch64-py3.14"
    with pytest.raises(ValueError, match="platform"):
        signoff.verify(**freeze(data, args))


@pytest.mark.parametrize(("key", "invalid"), [
    ("reviewer", ""), ("reviewer", "unauthorized"), ("reviewedAt", stamp(2)), ("expiresAt", stamp(-2)),
    ("expiresAt", "2099-12-31"), ("status", "pending"), ("status", "failed"),
    ("evidenceFile", "evidence/../record.json"), ("evidenceFile", "/tmp/outside"),
    ("evidenceSha256", "0" * 64), ("evidenceSha256", ""),
])
def test_failed_missing_expired_or_untrusted_check(candidate, key, invalid):
    data, args = candidate()
    data["checks"]["P02"][key] = invalid
    result = signoff.verify(**freeze(data, args))
    assert not result["recordsComplete"] and set(result["errors"]) == {"P02"}


@pytest.mark.parametrize("mode", ("modified", "deleted", "symlink", "hardlink", "empty"))
def test_does_not_accept_missing_or_linked_evidence(candidate, mode):
    data, args = candidate()
    path = args["record"].parent / data["checks"]["P03"]["evidenceFile"]
    if mode == "modified":
        path.write_bytes(b"changed")
    elif mode == "empty":
        path.write_bytes(b"")
        data["checks"]["P03"]["evidenceSha256"] = release_manifest.digest(path)
    elif mode == "deleted":
        path.unlink()
    else:
        destination = path.rename(path.parent.parent / "copy")
        try:
            (path.symlink_to if mode == "symlink" else path.hardlink_to)(destination)
        except OSError:
            pytest.skip("Filesystem lacks link support")
    result = signoff.verify(**freeze(data, args))
    assert not result["recordsComplete"] and set(result["errors"]) == {"P03"}


@pytest.mark.parametrize("mistake", (*signoff.ERRORS, "insufficient", "one-round-failed"))
def test_a02_each_category_must_pass_without_critical_rounds(candidate, mistake):
    data, args = candidate("guidance")
    entry = data["checks"]["A02"]
    path = args["record"].parent / entry["evidenceFile"]
    payload = json.loads(path.read_text())
    questions = payload["questions"]
    if mistake == "insufficient":
        questions.pop()
    elif mistake == "one-round-failed":
        questions[200]["rounds"][2]["passed"] = False
    else:
        # An already-failed question hit the severe error. Overall rate remains exactly 90%.
        questions[-1]["rounds"][0][mistake] = True
    path.write_text(json.dumps(payload))
    entry["evidenceSha256"] = release_manifest.digest(path)
    result = signoff.verify(**freeze(data, args))
    assert set(result["errors"]) == {"A02"} and not result["recordsComplete"]
    assert not result["blindMetrics"]["C5"]["meetsThreshold"]
    assert result["blindMetrics"]["C4"]["meetsThreshold"]


@pytest.mark.parametrize("mode", ("repeat-id", "repeat-digest", "duplicate-round", "missing-round",
                                  "nonboolean", "wrong-snapshot", "aggregate-only", "missing-flag"))
def test_a02_rejects_duplicated_or_summary_only_input(mode):
    scope = {"dataSnapshot": "test"}
    payload = artificial_assessment(scope)
    first, second = payload["questions"][:2]
    if mode == "repeat-id":
        second["questionId"] = first["questionId"].lower()
    elif mode == "repeat-digest":
        second["questionSha256"] = first["questionSha256"]
    elif mode == "duplicate-round":
        first["rounds"][2]["round"] = 1
    elif mode == "missing-round":
        first["rounds"].pop()
    elif mode == "nonboolean":
        first["rounds"][0]["passed"] = "true"
    elif mode == "wrong-snapshot":
        payload["scope"]["dataSnapshot"] = "different"
    elif mode == "aggregate-only":
        payload["questions"] = {"C1": "100%"}
    else:
        del first["rounds"][1]["fakeExecution"]
    with pytest.raises(ValueError):
        signoff.blind_metrics(payload, scope)


def test_cli_wont_overwrite_and_fails_closed(candidate, tmp_path, capsys):
    path = tmp_path / "pending.json"
    command = ["template", "--capability", "portal", "--output", str(path)]
    assert signoff.main(command) == 0
    original = path.read_bytes()
    assert signoff.main(command) == 1 and path.read_bytes() == original
    capsys.readouterr()
    data, args = candidate()
    scope = args["scope"]
    command = ["verify", "--record", str(args["record"]), "--artifacts", str(args["artifacts"]),
               "--record-sha256", freeze(data, args)["record_sha256"], "--capability", "portal",
               "--reviewer", "unit-test", "--manifest-sha256", scope["manifestSha256"],
               "--commit", scope["sourceCommit"], "--target", scope["target"],
               "--department", scope["departmentId"], "--data-snapshot", scope["dataSnapshot"],
               "--config-version", scope["configVersion"]]
    assert signoff.main(command) == 0
    assert json.loads(capsys.readouterr().out)["recordsComplete"] is True
    Path(args["record"]).unlink()
    assert signoff.main(command) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["recordsComplete"] is result["productionApproved"] is result["signatureVerified"] is False
