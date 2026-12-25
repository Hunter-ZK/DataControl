"""Inspect native governance and queue state. Print aggregate JSON only.

Exit 0 healthy, 1 findings, 2 check failed, 3 another replica holds the inspection lock.
The timer is read-only. --cleanup explicitly removes one batch of already expired
guidance references older than 24 hours, never tasks, approvals, issues or audits.
"""
import argparse
from datetime import UTC, datetime, timedelta
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import Engine, and_, delete, func, or_, select, text

from backend.app.core import scoped_permissions as rights
from backend.app.db.guidance_models import GuidanceRun
import backend.app.db.metric_models  # noqa: F401 - include metric governance in isolated health checks
from backend.app.db.organization_models import RolePermission, ScopedRole

BATCH = 1000

# Work exclusively with relational keys and aggregates. Do not load questions,
# names, evidence text, task payloads, user identifiers or audit details into logs.
CHECKS = {
    "invalidAssetScopes": """
        SELECT COUNT(*) FROM sys_asset_scope s
        LEFT JOIN ast_dataset a ON a.asset_id=s.dataset_id AND a.owner_tenant_id=s.tenant_id
        LEFT JOIN sys_department d ON d.id=s.department_id AND d.tenant_id=s.tenant_id
        WHERE a.asset_id IS NULL OR d.id IS NULL""",
    "invalidBindings": """
        SELECT COUNT(*) FROM sys_role_binding b
        LEFT JOIN sys_membership m ON b.user_id=m.user_id AND b.tenant_id=m.tenant_id
        LEFT JOIN sys_user u ON b.user_id=u.id AND u.role='SCOPED'
        LEFT JOIN sys_scoped_role r ON b.tenant_id=r.tenant_id AND b.role_code=r.code
        LEFT JOIN sys_department d ON b.tenant_id=d.tenant_id AND b.department_id=d.id
        WHERE m.user_id IS NULL OR u.id IS NULL OR r.code IS NULL
           OR (b.department_id IS NULL AND (b.role_code<>'UNIT_ADMIN' OR r.kind<>'BUILTIN'))
           OR (b.department_id IS NOT NULL AND (d.id IS NULL OR b.role_code='UNIT_ADMIN'))""",
    "invalidRulePublications": """
        SELECT COUNT(*) FROM biz_scoped_knowledge_rule r
        LEFT JOIN sys_asset_scope s ON s.dataset_id=r.dataset_id AND s.tenant_id=r.tenant_id
                                    AND s.department_id=r.department_id
        WHERE r.status='PUBLISHED' AND (s.dataset_id IS NULL OR r.reviewer_id IS NULL OR r.publisher_id IS NULL
           OR r.author_id=r.reviewer_id OR r.author_id=r.publisher_id OR r.reviewer_id=r.publisher_id
           OR length(trim(coalesce(r.review_note,'')))<10)""",
    "invalidMetricApprovals": """
        SELECT COUNT(*) FROM biz_scoped_metric_version v
        WHERE (v.status IN ('PUBLISHED','WITHDRAWN') AND
              (v.published_at IS NULL OR v.publisher_id IS NULL OR v.reviewer_id IS NULL
               OR v.author_id=v.reviewer_id OR v.author_id=v.publisher_id OR v.publisher_id=v.reviewer_id
               OR length(trim(coalesce(v.review_note,'')))<10))
           OR (v.published_at IS NOT NULL AND v.status NOT IN ('PUBLISHED','WITHDRAWN'))""",
    "invalidMetricSources": """
        SELECT COUNT(*) FROM biz_metric_binding b
        JOIN biz_scoped_metric_version v ON b.version_id=v.id
        JOIN biz_scoped_metric m ON m.id=v.metric_id
        LEFT JOIN sys_asset_scope s ON b.dataset_id=s.dataset_id AND m.tenant_id=s.tenant_id
                                    AND m.department_id=s.department_id
        LEFT JOIN ast_dataset a ON b.dataset_id=a.asset_id AND a.owner_tenant_id=m.tenant_id
                               AND a.layer_code='ADS' AND a.status='ONLINE' AND a.table_name=b.table_name
        LEFT JOIN ast_column c ON c.dataset_id=b.dataset_id AND c.asset_id=b.column_id
                              AND c.column_name=b.column_name AND c.data_type=b.field_type
        WHERE v.status='PUBLISHED' AND (s.dataset_id IS NULL OR a.asset_id IS NULL OR c.asset_id IS NULL)""",
    "invalidMetricDependencies": """
        SELECT COUNT(*) FROM rel_metric_dependency e
        JOIN biz_scoped_metric_version v ON e.version_id=v.id
        JOIN biz_scoped_metric m ON v.metric_id=m.id
        LEFT JOIN biz_scoped_metric_version p ON e.input_id=p.id
        LEFT JOIN biz_scoped_metric i ON p.metric_id=i.id AND m.tenant_id=i.tenant_id
                                     AND m.department_id=i.department_id
        WHERE v.status='PUBLISHED' AND (i.id IS NULL OR i.id=m.id OR p.published_at IS NULL
                                      OR p.valid_from>v.valid_from OR p.published_at>v.published_at)""",
    "invalidReportSources": """
        SELECT COUNT(*) FROM biz_report_version v
        LEFT JOIN biz_report_item i ON v.item_id=i.id
        LEFT JOIN sys_asset_scope s ON s.dataset_id=v.dataset_id AND s.tenant_id=i.tenant_id
                                   AND s.department_id=i.department_id
        LEFT JOIN ast_dataset a ON a.asset_id=v.dataset_id AND a.owner_tenant_id=i.tenant_id
                               AND a.status='ONLINE' AND a.table_name=v.table_name
        LEFT JOIN ast_column c ON c.asset_id=v.column_id AND c.dataset_id=v.dataset_id
                              AND c.column_name=v.column_name
        WHERE v.status='PUBLISHED' AND (s.dataset_id IS NULL OR a.asset_id IS NULL OR c.asset_id IS NULL
           OR trim(v.source_title)='' OR trim(v.source_clause)='')""",
    "versionGaps": """
        SELECT COUNT(*) FROM (
            SELECT i.id FROM biz_report_item i LEFT JOIN biz_report_version v ON v.item_id=i.id
            GROUP BY i.id HAVING COUNT(v.id)=0 OR COUNT(v.id)<>MAX(v.version) OR MIN(v.version)<>1
        ) gaps""",
    "invalidIntervals": """
        WITH timeline AS (
            SELECT valid_from, valid_to,
                   lead(valid_from) OVER (PARTITION BY item_id ORDER BY version) AS next_date
            FROM biz_report_version WHERE published_at IS NOT NULL AND superseded_at IS NULL
        )
        SELECT COUNT(*) FROM timeline
        WHERE valid_to<=valid_from OR next_date<=valid_from OR valid_to>next_date""",
    "invalidDecisions": """
        WITH decisions AS (
            SELECT version_id, MIN(revision) AS first_rev, MAX(revision) AS last_rev, COUNT(*) AS n
            FROM biz_report_decision GROUP BY version_id
        )
        SELECT COUNT(*) FROM biz_report_version v
        LEFT JOIN decisions d ON d.version_id=v.id
        LEFT JOIN biz_report_decision last_event ON last_event.version_id=v.id AND last_event.revision=v.revision
        WHERE d.version_id IS NULL OR d.first_rev<>1 OR d.last_rev<>v.revision OR d.n<>v.revision
            OR (v.status='DRAFT' AND last_event.action NOT IN ('create','edit','transfer'))
            OR (v.status='PENDING_REVIEW' AND last_event.action<>'submit')
            OR (v.status='APPROVED' AND last_event.action<>'approve')
            OR (v.status='REJECTED' AND last_event.action NOT IN ('reject','transfer'))
            OR (v.status='PUBLISHED' AND (last_event.action<>'publish' OR v.superseded_at IS NOT NULL
                                          OR v.withdrawn_at IS NOT NULL))
            OR (v.status='SUPERSEDED' AND (last_event.action<>'supersede' OR v.superseded_at IS NULL))
            OR (v.status='WITHDRAWN' AND (last_event.action NOT IN ('withdraw','supersede')
                                          OR v.withdrawn_at IS NULL))""",
    "invalidHandover": """
        SELECT COUNT(*) FROM (
            SELECT d.version_id FROM biz_report_decision d
            LEFT JOIN biz_report_transfer t ON t.version_id=d.version_id AND t.revision=d.revision
            JOIN biz_report_version v ON v.id=d.version_id
            WHERE d.action='transfer' AND (
                t.version_id IS NULL OR length(trim(d.note))<5 OR d.actor_id IN (t.from_id, t.to_id)
                OR t.from_id <> COALESCE((
                    SELECT x.to_id FROM biz_report_transfer x
                    WHERE x.version_id=t.version_id AND x.revision<t.revision
                    ORDER BY x.revision DESC LIMIT 1
                ), v.author_id)
            )
            UNION ALL
            SELECT t.version_id FROM biz_report_transfer t
            LEFT JOIN biz_report_decision d ON d.version_id=t.version_id AND d.revision=t.revision
            WHERE d.version_id IS NULL OR d.action<>'transfer'
        ) invalid_transfers""",
    "invalidIssueHistory": """
        SELECT COUNT(*) FROM biz_report_issue f
        LEFT JOIN biz_report_issue_event e ON e.issue_id=f.id AND e.revision=f.revision
        WHERE f.revision<1 OR (f.revision>1 AND e.issue_id IS NULL)
            OR (f.status='RESOLVED' AND (e.action NOT IN ('CORRECTED','EXPLAINED')
                 OR f.resolver_id IS NULL OR f.resolved_at IS NULL OR e.actor_id<>f.resolver_id
                 OR e.recorded_at<>f.resolved_at OR e.note<>f.resolution
                 OR (e.action='CORRECTED' AND (f.resolved_version_id IS NULL
                                              OR e.replacement_id<>f.resolved_version_id))
                 OR (e.action='EXPLAINED' AND f.resolved_version_id IS NOT NULL)))
            OR (f.status='OPEN' AND (e.action IN ('CORRECTED','EXPLAINED')
                 OR f.resolver_id IS NOT NULL OR f.resolved_at IS NOT NULL OR f.resolved_version_id IS NOT NULL))""",
    "invalidApprovals": """
        SELECT COUNT(*) FROM biz_report_version v
        WHERE v.status IN ('PUBLISHED','SUPERSEDED','WITHDRAWN') AND (
            v.author_id=v.reviewer_id OR v.reviewer_id=v.publisher_id OR v.author_id=v.publisher_id
            OR length(trim(v.review_note))<5 OR NOT EXISTS (
                SELECT 1 FROM biz_report_decision p
                JOIN biz_report_decision r ON r.version_id=p.version_id AND r.revision=p.revision-1
                JOIN biz_report_decision a ON a.version_id=p.version_id AND a.revision=p.revision-2
                WHERE p.version_id=v.id AND p.action='publish' AND p.actor_id=v.publisher_id
                    AND r.action='approve' AND r.actor_id=v.reviewer_id AND r.note=v.review_note
                    AND a.action='submit' AND a.actor_id=COALESCE((
                        SELECT t.to_id FROM biz_report_transfer t
                        WHERE t.version_id=v.id AND t.revision<a.revision ORDER BY t.revision DESC LIMIT 1
                    ),v.author_id)
                    AND NOT EXISTS (
                        SELECT 1 FROM biz_report_transfer t
                        WHERE t.version_id=v.id AND t.to_id IN (r.actor_id,p.actor_id)
                    )
                    AND a.recorded_at<=r.recorded_at AND r.recorded_at<=p.recorded_at
                    AND p.recorded_at=v.published_at
            ))""",
    "unreconciledAudits": """
        WITH events AS (
            SELECT i.tenant_id, d.version_id AS obj, d.actor_id, 'REPORT_' || upper(d.action) AS action
            FROM biz_report_decision d
            JOIN biz_report_version v ON d.version_id=v.id JOIN biz_report_item i ON v.item_id=i.id
            UNION ALL
            SELECT i.tenant_id, f.id, f.reporter_id, 'REPORT_ISSUE_OPEN'
            FROM biz_report_issue f JOIN biz_report_version v ON f.version_id=v.id
            JOIN biz_report_item i ON i.id=v.item_id
            UNION ALL
            SELECT i.tenant_id, f.id, e.actor_id, CASE WHEN e.action IN ('CORRECTED','EXPLAINED')
                THEN 'REPORT_ISSUE_RESOLVED' ELSE 'REPORT_ISSUE_' || e.action END
            FROM biz_report_issue_event e JOIN biz_report_issue f ON f.id=e.issue_id
            JOIN biz_report_version v ON f.version_id=v.id JOIN biz_report_item i ON i.id=v.item_id
            UNION ALL
            SELECT tenant_id, id, publisher_id, 'SCOPED_RULE_PUBLISH' FROM biz_scoped_knowledge_rule
            WHERE status IN ('PUBLISHED','SUPERSEDED')
        ), expected AS (
            SELECT tenant_id,obj,actor_id,action,COUNT(*) AS n FROM events GROUP BY tenant_id,obj,actor_id,action
        ), org AS (
            SELECT tenant_id,object_id,actor_id,action,COUNT(*) AS n FROM sys_organization_audit
            WHERE action LIKE 'REPORT%' OR action='SCOPED_RULE_PUBLISH'
            GROUP BY tenant_id,object_id,actor_id,action
        ), central AS (
            SELECT target_id,user_id,action,COUNT(*) AS n FROM sys_audit_log
            WHERE target_type='ORGANIZATION' AND (action LIKE 'REPORT%' OR action='SCOPED_RULE_PUBLISH')
            GROUP BY target_id,user_id,action
        ), mismatches AS (
            SELECT 1 FROM expected e
            LEFT JOIN org o ON o.tenant_id=e.tenant_id AND o.object_id=e.obj AND o.actor_id=e.actor_id AND o.action=e.action
            LEFT JOIN central c ON c.target_id=e.obj AND c.user_id=e.actor_id AND c.action=e.action
            WHERE o.n IS NULL OR c.n IS NULL OR o.n<>e.n OR c.n<>e.n
            UNION ALL
            SELECT 1 FROM org o WHERE NOT EXISTS (
                SELECT 1 FROM expected e WHERE e.tenant_id=o.tenant_id AND e.obj=o.object_id
                  AND e.actor_id=o.actor_id AND e.action=o.action
            )
            UNION ALL
            SELECT 1 FROM central c WHERE NOT EXISTS (
                SELECT 1 FROM expected e WHERE e.obj=c.target_id AND e.actor_id=c.user_id AND e.action=c.action
            )
        )
        SELECT COUNT(*) FROM mismatches""",
    "overdueIssues": """
        SELECT COUNT(*) FROM biz_report_issue WHERE status='OPEN' AND created_at<:issue_cutoff""",
    "overdueQueue": """
        SELECT COUNT(*) FROM sys_scoped_work WHERE status='queued' AND available_at<:queue_cutoff""",
    "expiredLeases": """
        SELECT COUNT(*) FROM sys_scoped_work WHERE status='running' AND (lease_until IS NULL OR lease_until<=:now)""",
    "expiredWaits": """
        SELECT COUNT(*) FROM sys_scoped_work WHERE status IN ('awaiting_input','awaiting_review')
            AND updated_at<:idle_cutoff""",
    "unauthorizedActiveWork": """
        WITH grants AS (
            SELECT b.user_id,b.tenant_id,b.department_id FROM sys_role_binding b
            JOIN sys_scoped_role_permission p ON p.role_code=b.role_code AND p.tenant_id=b.tenant_id
            JOIN sys_membership m ON m.tenant_id=b.tenant_id AND m.user_id=b.user_id AND NOT m.must_change_password
            JOIN sys_user u ON u.id=b.user_id AND u.status='ENABLED' AND u.role='SCOPED'
            JOIN sys_tenant t ON t.id=b.tenant_id AND t.status='ENABLED'
            WHERE p.permission IN ('asset:read','agent:use')
            GROUP BY b.user_id,b.tenant_id,b.department_id HAVING COUNT(DISTINCT p.permission)=2
        )
        SELECT COUNT(*) FROM sys_scoped_work w
        LEFT JOIN grants g ON g.user_id=w.user_id AND g.tenant_id=w.tenant_id AND g.department_id=w.department_id
        LEFT JOIN sys_asset_scope s ON s.dataset_id=w.dataset_id AND s.tenant_id=w.tenant_id
                                   AND s.department_id=w.department_id
        LEFT JOIN ast_dataset a ON a.asset_id=w.dataset_id AND a.status='ONLINE' AND a.owner_tenant_id=w.tenant_id
        WHERE w.status IN ('queued','running','awaiting_input','awaiting_review')
            AND (g.user_id IS NULL OR s.dataset_id IS NULL OR a.asset_id IS NULL)""",
}


def _bad_permissions(db):
    # Follow the versioned permission catalogue instead of reproducing a second allowlist in SQL.
    allowed = or_(
        and_(ScopedRole.kind == "CUSTOM", RolePermission.permission.in_(rights.CUSTOM_PERMISSIONS)),
        *(and_(ScopedRole.kind == "BUILTIN", ScopedRole.code == code,
               RolePermission.permission.in_(permissions))
          for code, (_, permissions) in rights.BUILTINS.items()),
    )
    return db.scalar(select(func.count()).select_from(RolePermission).outerjoin(ScopedRole)
                     .where(or_(ScopedRole.code.is_(None), ~allowed)))


def _begin(db, cleanup):
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        if isinstance(db.get_bind(), Engine):
            db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"))
            if not cleanup:
                db.execute(text("SET TRANSACTION READ ONLY"))
        db.execute(text("SET LOCAL statement_timeout='10000ms'"))
        db.execute(text("SET LOCAL lock_timeout='2000ms'"))
        if not db.scalar(select(func.pg_try_advisory_xact_lock(721264, 6))):
            return None
        return db.scalar(select(func.timezone("UTC", func.current_timestamp())))
    if dialect != "sqlite":
        raise RuntimeError("Unsupported database")
    # Python's SQLite driver does not always open a transaction for a SELECT.
    conn = db.connection()
    if not conn.connection.driver_connection.in_transaction:
        conn.exec_driver_sql("BEGIN IMMEDIATE" if cleanup else "BEGIN")
    return datetime.now(UTC).replace(tzinfo=None)


def run(factory, *, cleanup=False, issue_hours=48, queue_minutes=10):
    if not (1 <= issue_hours <= 8760 and 1 <= queue_minutes <= 1440):
        raise ValueError("Invalid monitoring thresholds")
    with factory() as db, db.begin():
        now = _begin(db, cleanup)
        if now is None:
            return {"status": "busy"}
        params = {"now": now, "issue_cutoff": now - timedelta(hours=issue_hours),
                  "queue_cutoff": now - timedelta(minutes=queue_minutes), "idle_cutoff": now - timedelta(days=7)}
        checks = {}
        for key, sql in CHECKS.items():
            binds = {name: value for name, value in params.items() if ":" + name in sql}
            checks[key] = db.scalar(text(sql).bindparams(**binds))
        checks["invalidPermissions"] = _bad_permissions(db)
        queued = db.scalar(text("SELECT COUNT(*) FROM sys_scoped_work WHERE status='queued'"))
        expired = and_(GuidanceRun.expires_at <= now, GuidanceRun.created_at < now - timedelta(hours=24))
        eligible = db.scalar(select(func.count()).select_from(GuidanceRun).where(expired))
        deleted = 0
        if cleanup and eligible:
            batch = (select(GuidanceRun.id).where(expired)
                     .order_by(GuidanceRun.expires_at, GuidanceRun.id).limit(BATCH))
            deleted = db.execute(delete(GuidanceRun).where(expired, GuidanceRun.id.in_(batch))
                                 .execution_options(synchronize_session=False)).rowcount
        return {"status": "alert" if any(checks.values()) else "ok", "at": now.isoformat() + "Z",
                "checks": checks, "queued": queued, "issueHours": issue_hours, "queueMinutes": queue_minutes,
                "cleanupRequested": cleanup, "eligibleGuidance": eligible, "deletedGuidance": deleted}


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError("Invalid arguments")


def main(argv=None):
    parser = _Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cleanup", action="store_true", help="Delete up to 1000 expired guidance references")
    parser.add_argument("--issue-hours", type=int, default=48, help="Flag issues open longer than this (default 48)")
    parser.add_argument("--queue-minutes", type=int, default=10, help="Flag runnable work overdue by this (default 10)")
    try:
        args = parser.parse_args(argv)
        if not os.environ.get("DATACONTROL_DATABASE_URL"):
            raise RuntimeError("Explicit database URL required")
        from backend.app.core import access_policy, portal_runtime
        from backend.app.db.session import SessionLocal

        access_policy.check_startup()
        if access_policy.ENV == "staging":
            with SessionLocal() as db:
                portal_runtime.assert_ready(db)
        result = run(SessionLocal, **vars(args))
    except Exception:
        # Database errors can embed DSNs, SQL parameters and raw record values.
        result = {"status": "error", "reason": "Check arguments, runtime profile, schema and database access."}
    print(json.dumps(result, sort_keys=True))
    return {"ok": 0, "alert": 1, "error": 2, "busy": 3}[result["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
