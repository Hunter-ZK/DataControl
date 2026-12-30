"""Offline rechecks for a single department's independent portal review.

Inputs are de-identified observations. This module never loads credentials,
opens a database, generates traffic or promotes a candidate.
"""
from __future__ import annotations

from math import isfinite
from statistics import median
import unicodedata

if __package__:
    from . import native_signoff as ns
else:
    import native_signoff as ns


def require(ok, message):
    if not ok:
        raise ValueError(message)


def identity(value):
    return unicodedata.normalize("NFKC", ns._identifier(value, "identifier")).casefold()


def distinct(values, minimum=1):
    require(isinstance(values, list) and len(values) >= minimum, "Insufficient observations")
    result = {identity(value) for value in values}
    require(len(result) == len(values), "Identifiers must be distinct")
    return result


def count(n, minimum=0):
    require(type(n) is int and n >= minimum, "Invalid count or insufficient samples")
    return n


def duration(n, maximum=None, *, zero=False):
    require(type(n) in (int, float) and isfinite(n) and (n >= 0 if zero else n > 0)
            and (maximum is None or n <= maximum), "Invalid or over-budget timing")
    return n


def checked(data, required):
    for flag in required:
        require(data[flag] is True, "Missing independent check: " + flag)


def search_metrics(data):
    """Per-question ranks, never percentages reported by a candidate."""
    ns._exact(data, ("visible", "restricted", "missedVisible", "unauthorized", "questions"), "P05")
    count(data["visible"], 100)
    count(data["restricted"], 20)
    require(count(data["missedVisible"]) == count(data["unauthorized"]) == 0, "Visibility matrix failed")
    questions = data["questions"]
    require(isinstance(questions, list) and len(questions) >= 200, "Need 200 independent queries")
    seen, exact, top_five, singles, found, expected = set(), 0, 0, 0, 0, 0
    for question in questions:
        ns._exact(question, ("questionSha256", "kind", "expected", "returned"), "search question")
        digest = ns._sha(question["questionSha256"])
        require(digest not in seen, "Repeated search question")
        seen.add(digest)
        kind = question["kind"]
        require(kind in ("canonical", "single", "multi"), "Invalid search type")
        distinct(question["expected"])
        targets = set(question["expected"])
        require((kind == "multi") == (len(targets) > 1), "Inconsistent search cardinality")
        returned = question["returned"]
        require(isinstance(returned, list), "Expected ranked results")
        distinct(returned, 0)
        hits = set(returned)
        if kind == "multi":
            found += len(targets & hits)
            expected += len(targets)
        else:
            singles += 1
            top_five += bool(targets & set(returned[:5]))
            if kind == "canonical":
                exact += 1
                require(returned and returned[0] in targets, "Canonical name not first")
    require(exact and singles > exact and expected and top_five * 100 >= singles * 95
            and found * 100 >= expected * 95, "Missing search stratum or recall below 95%")
    return dict(questions=len(seen), canonical=exact, topFive=top_five, singles=singles,
                multiHits=found, multiTargets=expected)


def usability(data):
    ns._exact(data, ("sessions", "retry503", "revocationCleared", "noFalsePrompts"), "P07")
    checked(data, ("retry503", "revocationCleared", "noFalsePrompts"))
    users, departments, orders, old, new, passed = set(), set(), set(), [], [], 0
    require(isinstance(data["sessions"], list), "Expected observation rows")
    for row in data["sessions"]:
        ns._exact(row, ("participant", "department", "order", "oldTask", "newTask", "equivalent",
                        "oldSeconds", "newSeconds", "independent", "region", "period", "source"), "P07 row")
        key = identity(row["participant"])
        require(key not in users, "Duplicate participant")
        users.add(key)
        departments.add(identity(row["department"]))
        require(row["order"] in ("old-first", "new-first"), "Missing tool order")
        orders.add(row["order"])
        require(row["equivalent"] is True and identity(row["oldTask"]) != identity(row["newTask"]),
                "Need distinct comparable tasks")
        old.append(duration(row["oldSeconds"]))
        new.append(duration(row["newSeconds"]))
        flags = [row[name] for name in ("independent", "region", "period", "source")]
        require(all(type(v) is bool for v in flags), "Invalid observation result")
        passed += all(flags) and new[-1] <= 120
    require(len(users) >= 10 and len(departments) >= 2 and len(orders) == 2
            and passed * 10 >= 9 * len(users), "Independent task completion below target")
    require(median(new) * 10 <= median(old) * 7, "Median time reduction below 30%")
    return dict(users=len(users), passed=passed, oldMedian=median(old), newMedian=median(new))


# Separate task-free controls for each scenario. The reference mix is 30% field
# search, 20% report search, 20% table detail, 20% definition and 10% navigation.
ROUTES = {"field": 3, "reports": 2, "table": 2, "definition": 2, "me": 1}
SCENARIOS = {"steady": (20, 1800), "burst": (40, 300), "nodeExit": (20, 1800),
             "slowModel": (20, 1800), "endurance": (20, 28800)}


def response_metrics(row, planned, jobs):
    ns._exact(row, ("runId", "planned", "sent", "missed", "errors", "wrongEmpty", "queueMs", "responses",
                    "pageP95Ms", "approvalMs", "publicationMs", "tasks", "taskP95Ms"), "load result")
    require(count(row["planned"]) == count(row["sent"]) == planned, "Incorrect planned/sent count")
    require(all(count(row[k]) == 0 for k in ("missed", "errors", "wrongEmpty")), "Lost or incorrect responses")
    duration(row["queueMs"], zero=True)
    duration(row["pageP95Ms"], 2500)
    duration(row["approvalMs"], 2000)
    duration(row["publicationMs"], 60000)
    require(count(row["tasks"]) == jobs, "Wrong number of completed long tasks")
    task_limits = {"ack": 1000, "firstAnswer": 8000, "claim": 30000} if jobs else {}
    ns._exact(row["taskP95Ms"], task_limits, "task timings")
    for key, limit in task_limits.items():
        duration(row["taskP95Ms"][key], limit)
    ns._exact(row["responses"], ROUTES, "measured endpoints")
    p95 = {}
    for key, weight in ROUTES.items():
        metrics = row["responses"][key]
        ns._exact(metrics, ("count", "p95Ms", "p99Ms"), "endpoint metrics")
        require(count(metrics["count"]) * 10 == planned * weight, "Missing sample or wrong action mix")
        p95[key] = duration(metrics["p95Ms"], 1000)
        require(duration(metrics["p99Ms"], 2000) >= p95[key], "Invalid percentile order")
    return p95


def capacity(data, *, servers, mixed):
    ns._exact(data, ("loadHost", "serviceHosts", "runs"), "P08")
    require(distinct(data["serviceHosts"], 2) == servers and identity(data["loadHost"]) not in servers,
            "Require independent load and service hosts")
    expected = {(name, i) for name in SCENARIOS if mixed or name != "slowModel"
                for i in range(1, 2 if name == "endurance" else 4)}
    require(isinstance(data["runs"], list), "Missing measured runs")
    identifiers = []
    for row in data["runs"]:
        ns._exact(row, ("scenario", "round", "sessions", "warmupSeconds", "seconds", "rate", "control", "mixed",
                        "nodeExited", "recoverySeconds"), "P08 scenario")
        name = row["scenario"]
        pair = (name, count(row["round"], 1))
        require(pair in expected, "Duplicate or undefined scenario")
        expected.remove(pair)
        rate, seconds = SCENARIOS[name]
        require(count(row["rate"]) == rate and count(row["seconds"]) == seconds, "Wrong workload profile")
        count(row["sessions"], 200)
        count(row["warmupSeconds"], 600)
        require(row["nodeExited"] is (name == "nodeExit"), "Missing node-exit control")
        if name == "burst":
            duration(row["recoverySeconds"], 300, zero=True)
        else:
            require(row["recoverySeconds"] is None, "Unexpected burst metric")
        baseline = response_metrics(row["control"], rate * seconds, 0)
        identifiers.append(row["control"]["runId"])
        if mixed:
            measured = response_metrics(row["mixed"], rate * seconds, seconds // 60 + (3 if name == "burst" else 0))
            identifiers.append(row["mixed"]["runId"])
            require(all(measured[key] * 10 <= baseline[key] * 11 for key in ROUTES),
                    "P95 increase exceeds 10%")
        else:
            require(row["mixed"] is None, "Unreviewed workload profile")
    require(not expected, "Missing rounds, control or endurance")
    distinct(identifiers)
    return {"observations": len(identifiers), "mixed": mixed}


# Include the 0036 inventory, formal reference and case versions, corrections, metadata contracts, Agent policy, registry, frozen bindings, dependency graph and usage in recovery.
SCHEMA_TABLES = frozenset("""
    alembic_version ast_catalog ast_change_log ast_column ast_common_sql ast_common_sql_dataset ast_dataset
    ast_dataset_tag ast_tag biz_business_rule biz_business_rule_asset biz_metric biz_report_decision
    biz_report_issue biz_report_issue_event biz_report_item biz_report_transfer biz_report_version
    biz_scoped_metric biz_scoped_metric_version biz_metric_binding rel_metric_dependency evt_metric_visit
    biz_scoped_knowledge_rule biz_stat_system rel_column_lineage rel_table_lineage std_category std_code_table
    std_code_value std_data_standard std_word_root sys_agent_business_task sys_agent_conversation sys_agent_debug_event
    sys_agent_run_grant sys_agent_task_artifact sys_agent_task_checkpoint sys_agent_task_decision sys_agent_tool_event
    sys_agent_turn sys_asset_scope sys_audit_log sys_auth_session sys_department sys_favorite sys_knowledge_epoch
    sys_login_throttle sys_membership sys_naming_run sys_organization_audit sys_role_binding sys_scoped_guidance
    sys_scoped_role sys_scoped_role_permission sys_scoped_work sys_scoped_work_artifact sys_scoped_work_event
    sys_search_history sys_tenant sys_user sys_view_log
    biz_reference_version biz_metric_case biz_inventory_point
    sys_agent_tool_grant sys_agent_classification sys_agent_restricted_approval sys_agent_profile_version sys_metadata_contract biz_metadata_correction
""".split())


def recovery(data):
    ns._exact(data, ("sourceHost", "targetHost", "recoverySeconds", "lostSeconds", "sourceTables", "targetTables",
                     "postBackupApprovals", "replayedApprovals", "postBackupRevocations", "replayedRevocations",
                     "auditMismatch", "oldSessionDenied", "independentCluster", "alerted", "failedOver"), "P10")
    distinct([data["sourceHost"], data["targetHost"]], 2)
    checked(data, ("oldSessionDenied", "independentCluster", "alerted", "failedOver"))
    duration(data["recoverySeconds"], 1800)
    duration(data["lostSeconds"], 300, zero=True)
    for group in ("Approvals", "Revocations"):
        require(distinct(data["postBackup" + group]) == distinct(data["replayed" + group]),
                "Missing or extra governance replay")
    require(count(data["auditMismatch"]) == 0, "Audit reconciliation failed")
    tables = data["sourceTables"]
    require(isinstance(tables, dict) and SCHEMA_TABLES.issubset(tables) and tables == data["targetTables"],
            "Incomplete or unequal table inventory")
    for name, checksum in tables.items():
        identity(name)
        ns._sha(checksum)
    return {"matchedTables": len(tables), "recoverySeconds": data["recoverySeconds"],
            "lostSeconds": data["lostSeconds"]}


FLAGS = {
    "P01": ("offlineInstall", "separateDomains", "adminNetwork", "configRefused", "modelFree", "installVerified"),
    "P02": ("emptyDatabase", "upgradeFrom0023", "concurrentGrants", "concurrentPublishing",
            "concurrentWithdrawal", "sameNamesIsolated", "failoverReconciled"),
    "P03": ("adminMFA", "disabledDenied", "accountProtection", "sharedEgress"),
    "P04": ("suggestions", "totals", "detail", "history", "relationships", "cache", "download",
            "oldLinks", "revocationNextRead"),
    "P06": ("threeActors", "conflicts", "futureVersion", "withdrawal", "historicalFeedback",
            "handover", "twoPathsSamePeriod"),
    "P09": ("livenessAndReadiness", "redactedTracing", "alertDelivered", "trafficStopTested"),
    "P11": ("independentSignatureReview", "sbom", "licenses", "noEgress", "securityReview", "rollback"),
}
EXTRAS = {"P01": ("hosts",), "P03": ("logins60s", "logins300s", "falseLimits"),
          "P04": ("units", "unauthorizedReads")}


def assess(key, rows, *, servers, mixed):
    if key == "P05":
        return search_metrics(rows)
    if key == "P07":
        return usability(rows)
    if key == "P08":
        return capacity(rows, servers=servers, mixed=mixed)
    if key == "P10":
        return recovery(rows)
    ns._exact(rows, (*FLAGS[key], *EXTRAS.get(key, ())), key)
    checked(rows, FLAGS[key])
    if key == "P01":
        require(distinct(rows["hosts"], 2) == servers, "Host mismatch")
    elif key == "P03":
        count(rows["logins60s"], 50)
        count(rows["logins300s"], 200)
        require(count(rows["falseLimits"]) == 0, "Legitimate login refused")
    elif key == "P04":
        require(isinstance(rows["units"], dict), "Expected unit matrix")
        distinct(list(rows["units"]), 2)
        for departments in rows["units"].values():
            distinct(departments, 2)
        require(count(rows["unauthorizedReads"]) == 0, "Unauthorized reads")
    return {"checked": True}
