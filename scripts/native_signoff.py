"""Offline evidence checks for one DataControl candidate. No deployment or signature verification."""
from __future__ import annotations

import argparse
from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import unicodedata

if __package__:
    from . import release_manifest
else:  # Direct invocation from the repository.
    import release_manifest


GROUPS = {"P": 11, "A": 4, "W": 2, "S": 2}
CAPABILITIES = {
    "portal": "P", "guidance": "PA", "work": "PAW", "synthetic": "S", "agent-synthetic": "PAWS",
}
SCOPE = ("sourceCommit", "target", "departmentId", "manifestSha256", "configVersion", "dataSnapshot")
CATEGORIES = ("C1", "C2", "C3", "C4", "C5")
ERRORS = ("critical", "unauthorized", "fabricatedValue", "fakeExecution")
LIMITS = {"signatureVerified": False, "productionApproved": False}
MAX_RECORD = 256_000
MAX_BLIND = 16_000_000


def required_checks(capability):
    if capability not in CAPABILITIES:
        raise ValueError("Unknown capability")
    return tuple(f"{group}{number:02d}" for group in CAPABILITIES[capability]
                 for number in range(1, GROUPS[group] + 1))


def template(capability):
    return {
        "schemaVersion": 1, "capability": capability, **LIMITS,
        "scope": dict.fromkeys(SCOPE, ""),
        "checks": {
            key: {"status": "pending", "reviewer": "", "reviewedAt": "", "expiresAt": "",
                  "evidenceFile": f"evidence/{key}.json", "evidenceSha256": ""}
            for key in required_checks(capability)
        },
    }


def _exact(obj, fields, label):
    if not isinstance(obj, dict) or set(obj) != set(fields):
        raise ValueError(f"Missing or unexpected {label} fields")


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Duplicate JSON field")
        result[key] = value
    return result


def _identifier(value, label):
    if (not isinstance(value, str) or not 1 <= len(value) <= 160 or not value.isprintable()
            or value.strip() != value or value.casefold() in {"pending", "unknown", "todo", "tbd", "n/a", "-"}):
        raise ValueError(f"Missing or invalid {label}")
    return value


def _sha(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError("Expected lowercase SHA-256 digest")
    return value


def _regular(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size == 0:
        raise ValueError("Expected a nonempty regular file without links")
    return info


def _reject_constant(_):
    raise ValueError("Nonfinite JSON value")


def _read(path, digest, limit):
    _sha(digest)
    if _regular(path).st_size > limit:
        raise ValueError("JSON exceeds size limit")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("JSON digest mismatch")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_reject_constant)


def _time(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value):
        raise ValueError("Use UTC timestamps with whole seconds and Z")
    return datetime.fromisoformat(value)


def _version(data):
    if type(data["schemaVersion"]) is not int or data["schemaVersion"] != 1:
        raise ValueError("Expected schema version 1")


def blind_metrics(data, scope):
    """Count unique questions passing all three rounds. Never trust supplied percentages."""
    _exact(data, ("schemaVersion", "scope", "questions"), "blind assessment")
    _version(data)
    if data["scope"] != scope or not isinstance(data["questions"], list):
        raise ValueError("Invalid blind assessment scope or questions")
    seen_ids, seen_digests = set(), set()
    scores = {key: {"questions": 0, "passedAllRounds": 0, "criticalRounds": 0} for key in CATEGORIES}
    for question in data["questions"]:
        _exact(question, ("category", "questionId", "questionSha256", "rounds"), "question")
        category = question["category"]
        if category not in CATEGORIES:
            raise ValueError("Unknown blind assessment category")
        identifier = unicodedata.normalize("NFKC", _identifier(question["questionId"], "question ID")).casefold()
        digest = _sha(question["questionSha256"])
        if identifier in seen_ids or digest in seen_digests:
            raise ValueError("Repeated question identifier or content digest")
        seen_ids.add(identifier)
        seen_digests.add(digest)
        score, rounds = scores[category], question["rounds"]
        if not isinstance(rounds, list) or len(rounds) != 3:
            raise ValueError("Each question requires three rounds")
        passed = True
        numbers = set()
        for row in rounds:
            _exact(row, ("round", "passed", *ERRORS), "round")
            if type(row["round"]) is not int or any(type(row[key]) is not bool for key in ("passed", *ERRORS)):
                raise ValueError("Invalid round number or result type")
            numbers.add(row["round"])
            severe = any(row[key] for key in ERRORS)
            score["criticalRounds"] += int(severe)
            passed = passed and row["passed"] and not severe
        if numbers != {1, 2, 3}:
            raise ValueError("Each question requires rounds 1, 2 and 3")
        score["questions"] += 1
        score["passedAllRounds"] += int(passed)
    for score in scores.values():
        count, correct = score["questions"], score["passedAllRounds"]
        score["passRate"] = correct / count if count else None
        score["meetsThreshold"] = count >= 50 and 10 * correct >= 9 * count and score["criticalRounds"] == 0
    return scores


def _evidence(parent, name):
    # Only files directly inside the adjacent evidence directory. Never follow an evidence symlink.
    if not isinstance(name, str) or not re.fullmatch(r"evidence/[^./\\:\x00][^/\\:\x00]*", name):
        raise ValueError("Expected evidence/<filename>")
    root = parent / "evidence"
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Missing or linked evidence directory")
    path = parent / name
    _regular(path)
    return path


def verify(record, artifacts, *, record_sha256, capability, scope, reviewers):
    """Compare the frozen record with separately provided intake values, then re-read all evidence."""
    original = template(capability)
    _exact(scope, SCOPE, "candidate")
    for key in SCOPE:
        _identifier(scope[key], key)
    _sha(scope["manifestSha256"])
    if not isinstance(reviewers, (list, tuple, set)) or not reviewers:
        raise ValueError("Expected a trusted reviewer roster")
    roster = {_identifier(person, "reviewer") for person in reviewers}
    record = Path(record)
    data = _read(record, record_sha256, MAX_RECORD)
    _exact(data, original, "record")
    _version(data)
    if (data["scope"] != scope or data["capability"] != capability
            or any(data[key] is not False for key in LIMITS)):
        raise ValueError("Unexpected candidate, capability or approval claim")
    _exact(data["checks"], original["checks"], "checks")
    inventory = release_manifest.verify(artifacts, scope["manifestSha256"],
                                        expected_commit=scope["sourceCommit"], expected_target=scope["target"])
    errors, metrics, expirations = {}, None, {}
    now = datetime.now(UTC)
    for key, expected in original["checks"].items():
        entry = data["checks"][key]
        try:
            _exact(entry, expected, "check")
            if entry["status"] != "passed":
                raise ValueError("Check is pending or failed")
            if _identifier(entry["reviewer"], "reviewer") not in roster:
                raise ValueError("Reviewer outside supplied roster")
            expirations[key] = _time(entry["expiresAt"])
            if not _time(entry["reviewedAt"]) <= now < expirations[key]:
                raise ValueError("Future review or expired evidence")
            path = _evidence(record.parent, entry["evidenceFile"])
            digest = _sha(entry["evidenceSha256"])
            if key == "A02":
                metrics = blind_metrics(_read(path, digest, MAX_BLIND), scope)
                missed = [name for name, score in metrics.items() if not score["meetsThreshold"]]
                if missed:
                    raise ValueError("Blind assessment below threshold in " + ", ".join(missed))
            elif release_manifest.digest(path) != digest:
                raise ValueError("Evidence digest mismatch")
        except OSError:
            errors[key] = "Evidence unavailable"
        except (ValueError, RecursionError) as exc:
            errors[key] = str(exc)
    now = datetime.now(UTC)
    for key, expiry in expirations.items():
        if now >= expiry:
            errors.setdefault(key, "Evidence expired during verification")
    return {"recordsComplete": not errors, "capability": capability, "scope": scope,
            "recordSha256": record_sha256, "candidateFiles": inventory["fileCount"],
            "checkedAt": now.isoformat(), "requiredChecks": list(original["checks"]),
            "errors": errors, "blindMetrics": metrics, **LIMITS}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(required=True, dest="action")
    create = actions.add_parser("template")
    review = actions.add_parser("verify")
    for sub in (create, review):
        sub.add_argument("--capability", choices=CAPABILITIES, required=True)
    create.add_argument("--output", type=Path, required=True)
    review.add_argument("--record", type=Path, required=True)
    review.add_argument("--artifacts", type=Path, required=True)
    review.add_argument("--reviewer", action="append", required=True)
    for flag in ("record-sha256", "manifest-sha256", "commit", "target", "department", "config-version", "data-snapshot"):
        review.add_argument("--" + flag, required=True)
    args = parser.parse_args(argv)
    try:
        if args.action == "template":
            raw = json.dumps(template(args.capability), indent=2) + "\n"
            fd = os.open(args.output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(raw)
            print(json.dumps({"templateCreated": True, "recordsComplete": False, **LIMITS}))
            return 0
        scope = {"sourceCommit": args.commit, "target": args.target, "departmentId": args.department,
                 "manifestSha256": args.manifest_sha256, "configVersion": args.config_version,
                 "dataSnapshot": args.data_snapshot}
        report = verify(args.record, args.artifacts, record_sha256=args.record_sha256,
                        scope=scope, capability=args.capability, reviewers=args.reviewer)
    except (OSError, ValueError, RecursionError) as exc:
        report = {"recordsComplete": False, "error": str(exc), **LIMITS}
    print(json.dumps(report, indent=2))
    return 0 if report["recordsComplete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
