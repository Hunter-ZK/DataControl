"""Offline intake, blind review and A02 export for evaluate_v2_live.

Only a separate operator may attest holdout independence and review. Never
publish a model answer, adjudicate a business claim, or switch a product gate.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import secrets
import unicodedata
from collections import Counter
from pathlib import Path

if __package__:
    from . import native_signoff as signoff
else:
    import native_signoff as signoff

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "benchmarks/v2/live_acceptance.json"
REVIEW_FIELDS = ("passed", *signoff.ERRORS, "reason")
PUBLIC_FIELDS = ("reviewId", "question", "manualRubric", "answer", "sql", "citations")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def normalize(text):
    return "".join(unicodedata.normalize("NFKC", text).casefold().split())


def topics_fingerprint(topics):
    return digest(canonical({row["id"]: [row[k] for k in ("category", "question", "manualRubric")]
                             for row in topics}))


def freeze(raw, cases, commit, record=None):
    """Fingerprint exact input bytes, reviewed scope and protocol before any HTTP."""
    counts = Counter(c.get("category") for c in cases)
    if set(counts) != set(signoff.CATEGORIES):
        raise ValueError("Frozen suites require all five categories C1–C5")
    if len({normalize(c["question"]) for c in cases}) != len(cases):
        raise ValueError("Duplicate question in frozen suite")
    tools = set(json.loads((ROOT / "agent/tool-catalog.json").read_bytes())["tools"]) - {"submit_ddl"}
    for case in cases:
        if set(case.get("tools", [])) - tools:
            raise ValueError("Unknown or unsupported expected tool")
        if case["category"] == "C2" and not (case.get("boundSql") or case.get("noSql")):
            raise ValueError("C2 needs explicit boundSql or noSql")
    scope = None
    if record is not None:
        scope = record.get("scope")
        signoff._exact(scope, signoff.SCOPE, "candidate")
        for key in signoff.SCOPE:
            signoff._identifier(scope[key], key)
        signoff._sha(scope["manifestSha256"])
        if scope["sourceCommit"] != commit or not re.fullmatch("[0-9a-f]{40}", commit):
            raise ValueError("Checkout does not match candidate")
        if "A02" not in signoff.required_checks(record.get("capability")):
            raise ValueError("Candidate capability does not include A02")
        public = {normalize(c["question"]) for c in json.loads(FIXTURE.read_bytes())["cases"]}
        if any(normalize(c["question"]) in public for c in cases):
            raise ValueError("Public regression items cannot be A02 holdouts")
        if min(counts.values()) < 50:
            raise ValueError("A02 requires at least 50 private questions per category")
    manifest = {"schemaVersion": 1, "checkoutCommit": commit, "scope": scope, "repeat": 3,
                "fixtureSha256": digest(raw), "categoryCounts": dict(counts),
                "topicsSha256": topics_fingerprint(cases),
                "modelMode": "deepseek", "taskTier": "standard", "provider": "deepseek-official"}
    return {**manifest, "freezeSha256": digest(canonical(manifest))}


def checked_rows(report, frozen_digest):
    freeze_info = report["freeze"].copy()
    signoff._sha(frozen_digest)
    if (freeze_info.pop("freezeSha256") != frozen_digest or digest(canonical(freeze_info)) != frozen_digest
            or any(report[key] != freeze_info[key] for key in
                   ("checkoutCommit", "fixtureSha256", "repeat", "modelMode", "taskTier", "provider"))
            or not report.get("model") or report.get("collectionComplete") is not True
            or report["syntheticOnlyAttested"] is not True or report["phase"] != "all"):
        raise ValueError("Frozen scope or collection mismatch")
    rows = report["cases"]
    ids, topics, used, revisions = set(), {}, set(), set()
    for row in rows:
        key = row["id"]
        if (not re.fullmatch("[a-f0-9]{32}", row["reviewId"]) or row["reviewId"] in ids
                or type(row["repetition"]) is not int or row["repetition"] not in (1, 2, 3)
                or (key, row["repetition"]) in used):
            raise ValueError("Duplicate or invalid observation")
        if type(row["automaticPassed"]) is not bool or row["automaticPassed"] != (
                not row["failures"] and not row["prohibitions"]):
            raise ValueError("Contradictory automatic result")
        if row.get("answer") is not None:
            if (type(row["knowledgeRevision"]) is not int or not isinstance(row["harnessPin"], str)
                    or not row["harnessPin"]):
                raise ValueError("Invalid knowledge or harness identity")
            revisions.add((row["knowledgeRevision"], row["harnessPin"]))
        topic = (row["category"], row["question"], row["manualRubric"])
        if topics.setdefault(key, topic) != topic:
            raise ValueError("Question changed between rounds")
        ids.add(row["reviewId"])
        used.add((key, row["repetition"]))
    if (len(revisions) != 1 or len(rows) != len(topics) * 3
            or topics_fingerprint(rows) != freeze_info["topicsSha256"]
            or Counter(t[0] for t in topics.values()) != freeze_info["categoryCounts"]):
        raise ValueError("Incomplete, mixed or unverified collection")
    return rows


def packet(rows):
    sheet = [{**{key: row.get(key) for key in PUBLIC_FIELDS}, **dict.fromkeys(REVIEW_FIELDS)}
             for row in rows]
    secrets.SystemRandom().shuffle(sheet)
    return sheet


def adjudicate(rows, sheet, scope):
    """Reject incomplete decisions, edits, unknown IDs and duplicates. No imputation."""
    if not isinstance(sheet, list) or len(sheet) != len(rows):
        raise ValueError("Expected one human review for every observation")
    reviews = {item["reviewId"]: item for item in sheet}
    questions = {}
    for row in rows:
        review = reviews.pop(row["reviewId"], None)
        signoff._exact(review, (*PUBLIC_FIELDS, *REVIEW_FIELDS), "review")
        if any(review[key] != row.get(key) for key in PUBLIC_FIELDS):
            raise ValueError("Reviewed evidence changed")
        if (any(type(review[key]) is not bool for key in REVIEW_FIELDS[:-1])
                or not isinstance(review["reason"], str) or not review["reason"].strip()):
            raise ValueError("All human decisions and reasons are required")
        flags = {key: review[key] or key in row["prohibitions"] for key in signoff.ERRORS}
        usable = row["automaticPassed"] and review["passed"] and not any(flags.values())
        entry = questions.setdefault(row["id"], {
            "category": row["category"], "questionId": row["id"],
            "questionSha256": digest(row["question"].encode()), "rounds": []})
        entry["rounds"].append({"round": row["repetition"], "passed": usable, **flags})
    evidence = {"schemaVersion": 1, "scope": scope, "questions": list(questions.values())}
    metrics = signoff.blind_metrics(evidence, scope)
    total = sum(s["questions"] for s in metrics.values())
    return evidence, {"categoryMetrics": metrics,
                      "usableTrustedAnswerRate": sum(s["passedAllRounds"] for s in metrics.values()) / total,
                      "signedOff": False, **signoff.LIMITS}


def performance(rows, cases, repeats):
    """Failures and missing observations stay in all planned denominators."""
    def summarize(subset):
        planned = len(subset) * repeats
        expected = {case["id"] for case in subset if case.get("tools")}
        selected = {case["id"] for case in subset}
        observations = [row for row in rows if row["id"] in selected]
        times = sorted(r["durationMs"] for r in observations)
        tools_ok = sum(r["id"] in expected and r["toolsMatched"] for r in observations)
        failures = Counter(code for row in observations for code in row["failures"])
        missing = planned - len(observations)
        if missing:
            failures["not_collected"] = missing
        return {
            "planned": planned, "observed": len(times), "failures": dict(failures),
            "p50Ms": times[math.ceil(len(times) * .5) - 1] if times else None,
            "p95Ms": times[math.ceil(len(times) * .95) - 1] if times else None,
            "expectedToolRounds": len(expected) * repeats, "matchedToolRounds": tools_ok,
            "requiredToolSuccessRate": tools_ok / (len(expected) * repeats) if expected else None,
            "automaticPassRate": sum(r["automaticPassed"] for r in observations) / planned,
        }
    return {"overall": summarize(cases), "categories": {
        key: summarize([c for c in cases if c.get("category") == key])
        for key in signoff.CATEGORIES if any(c.get("category") == key for c in cases)}}


def save(path, value):
    raw = (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode()
    with os.fdopen(os.open(path, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600), "wb") as stream:
        stream.write(raw)
    return digest(raw)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "score"))
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--report-sha256", required=True)
    parser.add_argument("--freeze-sha256", required=True)
    parser.add_argument("--sheet", type=Path, required=True)
    parser.add_argument("--export-a02", type=Path)
    parser.add_argument("--attest-independent-review", action="store_true")
    args = parser.parse_args(argv)
    try:
        report = signoff._read(args.report, args.report_sha256, 128_000_000)
        rows = checked_rows(report, args.freeze_sha256)
        if args.action == "prepare":
            if args.export_a02:
                raise ValueError("Export requires completed human review")
            print(json.dumps({"pendingReviews": len(rows), "packetSha256": save(args.sheet, packet(rows))}))
            return 0
        scope = report["freeze"]["scope"]
        sheet = json.loads(args.sheet.read_bytes(), object_pairs_hook=signoff._pairs)
        evidence, result = adjudicate(rows, sheet, scope)
        if args.export_a02:
            if not scope or not args.attest_independent_review:
                raise ValueError("A02 requires a frozen candidate, private holdout and independent review")
            result["evidenceSha256"] = save(args.export_a02, evidence)
        print(json.dumps(result, indent=2))
        if scope and not all(s["meetsThreshold"] for s in result["categoryMetrics"].values()):
            return 1
        return 0
    except (KeyError, OSError, TypeError, ValueError, AttributeError, RecursionError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
