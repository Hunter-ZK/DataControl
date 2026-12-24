"""Independent offline intake for R02–R04. Never enables a service or verifies identity.

The expected approval digest, deployment identity, unit and department must be
obtained separately from an authorized reviewer. No connection or secret inputs.
"""
from __future__ import annotations

import argparse
from datetime import UTC, datetime
import ipaddress
import json
from pathlib import Path
import re
from zipfile import BadZipFile

if __package__:
    from . import native_offline_layout as layout, native_signoff as ns, portal_evidence as evidence
else:
    import native_offline_layout as layout
    import native_signoff as ns
    import portal_evidence as evidence


require = evidence.require
LIMITS = {**ns.LIMITS, "runtimeEnabled": False, "identityVerified": False,
          "liveConfigurationVerified": False, "monthlyAvailabilityVerified": False}
HOST = re.compile(r"https://(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,62}")
RUNTIME = {
    "database": "postgresql-application", "schema": layout.SCHEMA, "databaseTLS": "verify-full",
    "credentials": "managed", "testCredentials": False, "demoAccounts": 0, "stopped": False,
    "adminMFA": True, "metadataOnly": True, "registrationDisabled": True, "separateSessionAudiences": True,
    "agentEnabled": False, "workerEnabled": False, "sqlEnabled": False, "outboundEnabled": False,
    "surfaces": ["portal", "admin"],
}
APPROVAL_FIELDS = ("schemaVersion", "scope", "operator", "tenantId", "signers", "reviewers",
                   "recordSha256", "runtimeSha256", "approvedAt", "expiresAt", "decision",
                   "receiptFile", "receiptSha256", "workload", "exceptionFile", "exceptionSha256")


def _receipt(base, filename, expected, seen):
    path = ns._evidence(base, filename)
    digest = ns._sha(expected)
    require(digest not in seen and ns.release_manifest.digest(path) == digest, "Duplicate or missing receipt")
    seen.add(digest)


def _runtime(data, permit, now):
    ns._exact(data, ("schemaVersion", "scope", "tenantId", "operator", "departmentIds",
                     "portalOrigin", "adminOrigin", "adminNetwork", "hostIds", "expiresAt", *RUNTIME), "runtime")
    ns._version(data)
    for field, value in RUNTIME.items():
        require(type(data[field]) is type(value) and data[field] == value, "Unsafe profile: " + field)
    require(all(data[k] == permit[k] for k in ("tenantId", "scope", "operator"))
            and data["departmentIds"] == [permit["scope"]["departmentId"]], "Incorrect runtime scope")
    expires = ns._time(data["expiresAt"])
    require(now < expires, "Expired runtime")
    left, right = data["portalOrigin"], data["adminOrigin"]
    require(left != right and all(len(url) <= 261 and HOST.fullmatch(url)
                                  and not url.endswith(".localhost") for url in (left, right)),
            "Require two canonical HTTPS domains")
    block = ipaddress.ip_network(data["adminNetwork"], strict=True)
    private_ranges = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16") if block.version == 4 else ("fc00::/7",)
    require(str(block) == data["adminNetwork"] and any(block.subnet_of(ipaddress.ip_network(net))
                                                       for net in private_ranges), "Expected private admin subnet")
    return evidence.distinct(data["hostIds"], 2), expires


def verify(*, approval, approval_sha256, operator, tenant, department, runtime, record, artifacts, installed):
    """Return intake results only. The existing formal-runtime denial stays in force."""
    now = datetime.now(UTC)
    base = record.parent
    seen = set()
    permit = ns._read(approval, approval_sha256, ns.MAX_RECORD)
    ns._exact(permit, APPROVAL_FIELDS, "approval")
    ns._version(permit)
    scope = permit["scope"]
    ns._exact(scope, ns.SCOPE, "candidate")
    for key, value in (("operator", operator), ("tenant", tenant), ("department", department)):
        ns._identifier(value, key)
    require(permit["decision"] == "approve-one-department-portal-review" and permit["operator"] == operator
            and permit["tenantId"] == tenant and scope["departmentId"] == department, "Wrong or missing authorization")
    approved = ns._time(permit["approvedAt"])
    expires = ns._time(permit["expiresAt"])
    require(approved <= now < expires, "Approval not in force")
    ns._exact(permit["signers"], ("platform", "security", "business"), "approval officers")
    officers = evidence.distinct([operator, *permit["signers"].values()], 4)
    roster = evidence.distinct(permit["reviewers"])
    require(not officers.intersection(roster), "Evidence reviewers must be independent")
    _receipt(base, permit["receiptFile"], permit["receiptSha256"], seen)
    require(permit["workload"] in ("mixed", "portal-only-exception"), "Unknown workload")
    mixed = permit["workload"] == "mixed"
    if mixed:
        require(permit["exceptionFile"] is None and permit["exceptionSha256"] is None, "Unexpected exception")
    else:
        _receipt(base, permit["exceptionFile"], permit["exceptionSha256"], seen)
    data = ns._read(runtime, permit["runtimeSha256"], ns.MAX_RECORD)
    hosts, runtime_expiry = _runtime(data, permit, now)
    # Normal P01–P11 rules still apply, including independent artifact inventory verification.
    result = ns.verify(record, artifacts, record_sha256=permit["recordSha256"], scope=scope,
                       capability="portal", reviewers=permit["reviewers"])
    require(result["recordsComplete"], "P01–P11 required evidence missing or expired")
    restored = layout.verify(artifacts, installed, digest=scope["manifestSha256"],
                             commit=scope["sourceCommit"], target=scope["target"], install=False)
    require(restored["payloadVerified"] is True and restored["schema"] == data["schema"], "Wrong installed payload")
    entries = ns._read(record, permit["recordSha256"], ns.MAX_RECORD)["checks"]
    deadlines = [expires, runtime_expiry]
    summaries = {}
    for key, entry in entries.items():
        try:
            checked_at = ns._time(entry["reviewedAt"])
            deadlines.append(ns._time(entry["expiresAt"]))
            digest = ns._sha(entry["evidenceSha256"])
            require(digest not in seen, "Evidence reused")
            seen.add(digest)
            content = ns._read(ns._evidence(base, entry["evidenceFile"]), digest, ns.MAX_BLIND)
            ns._exact(content, ("schemaVersion", "scope", "check", "tenantId", "runtimeSha256", "executor",
                                "completedAt", "rawFile", "rawSha256", "observations"), "observation")
            ns._version(content)
            require(content["scope"] == scope and content["check"] == key and content["tenantId"] == tenant
                    and content["runtimeSha256"] == permit["runtimeSha256"], "Scope mismatch")
            require(evidence.identity(content["executor"]) not in roster, "Self-review disallowed")
            require(ns._time(content["completedAt"]) <= checked_at <= approved, "Invalid review chronology")
            _receipt(base, content["rawFile"], content["rawSha256"], seen)
            observations = content["observations"]
            summaries[key] = evidence.assess(key, observations, servers=hosts, mixed=mixed)
            if key == "P04":
                require(department in observations["units"].get(tenant, []), "Different authorized unit")
            if key == "P07":
                require(any(row["department"] == department for row in observations["sessions"]),
                        "Missing authorized department")
        except (ValueError, TypeError, KeyError, OSError, OverflowError, RecursionError) as exc:
            raise ValueError("Invalid measurements: " + key) from exc
    require(datetime.now(UTC) < min(deadlines), "Expired during verification")
    return {"offlineChecksPassed": True, "summary": summaries, "approvalSha256": approval_sha256,
            "recordSha256": permit["recordSha256"], "runtimeSha256": permit["runtimeSha256"],
            "manifestSha256": scope["manifestSha256"], "validUntil": min(deadlines).isoformat(), **LIMITS}


def templates(root):
    """All measurements and authorizations intentionally start missing."""
    root.mkdir(mode=0o700, exist_ok=False)
    (root / "evidence").mkdir(mode=0o700)

    def new(name, data):
        with (root / name).open("x", encoding="utf-8") as stream:
            stream.write(json.dumps(data, indent=2) + "\n")

    record = ns.template("portal")
    scope = record["scope"]
    new("record.json", record)
    permit = dict.fromkeys(APPROVAL_FIELDS, "")
    permit.update(schemaVersion=1, scope=scope, decision="pending", reviewers=[],
                  signers=dict.fromkeys(("platform", "security", "business"), ""),
                  receiptFile="evidence/approval.pdf", exceptionFile=None, exceptionSha256=None)
    new("approval.json", permit)
    new("runtime.json", {"schemaVersion": 1, "scope": scope, "tenantId": "", "operator": "",
                         "departmentIds": [], "portalOrigin": "", "adminOrigin": "", "adminNetwork": "",
                         "hostIds": [], "expiresAt": "", **dict.fromkeys(RUNTIME)})
    blanks = {
        "P05": ("visible", "restricted", "missedVisible", "unauthorized", "questions"),
        "P07": ("sessions", "retry503", "revocationCleared", "noFalsePrompts"),
        "P08": ("loadHost", "serviceHosts", "runs"),
        "P10": ("sourceHost", "targetHost", "recoverySeconds", "lostSeconds", "sourceTables", "targetTables",
                "postBackupApprovals", "replayedApprovals", "postBackupRevocations", "replayedRevocations",
                "auditMismatch", "oldSessionDenied", "independentCluster", "alerted", "failedOver"),
    }
    for key, check in record["checks"].items():
        fields = blanks.get(key) or (*evidence.FLAGS[key], *evidence.EXTRAS.get(key, ()))
        new(check["evidenceFile"], {"schemaVersion": 1, "scope": scope, "check": key, "tenantId": "",
                                    "runtimeSha256": "", "executor": "", "completedAt": "",
                                    "rawFile": f"evidence/{key}.raw", "rawSha256": "",
                                    "observations": dict.fromkeys(fields)})


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = cli.add_subparsers(required=True, dest="action")
    commands.add_parser("template").add_argument("directory", type=Path)
    parser = commands.add_parser("verify", allow_abbrev=False)
    for name in ("approval", "runtime", "record", "artifacts", "installed"):
        parser.add_argument("--" + name, type=Path, required=True)
    for name in ("approval-sha256", "operator", "tenant", "department"):
        parser.add_argument("--" + name, required=True)
    options = vars(cli.parse_args(argv))
    try:
        if options.pop("action") == "template":
            templates(options["directory"])
            print(json.dumps({"templateCreated": True, "offlineChecksPassed": False, **LIMITS}))
            return 0
        result = verify(**options)
    except (ValueError, TypeError, KeyError, OverflowError, RecursionError, AttributeError, OSError, BadZipFile) as exc:
        # Do not log raw identity, filenames, config or parser errors from malformed data.
        check = str(exc) if isinstance(exc, ValueError) and re.fullmatch(r"Invalid measurements: P\d\d", str(exc)) else None
        result = {"offlineChecksPassed": False, "failedCheck": check, **LIMITS}
    print(json.dumps(result, indent=2))
    return 0 if result["offlineChecksPassed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
