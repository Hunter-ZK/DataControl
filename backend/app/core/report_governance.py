"""All reads receive already-authorized report/version IDs. No global directory fallback."""
from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import aliased

from backend.app.core import scoped_permissions as policy
from backend.app.db.models import User
from backend.app.db.organization_models import Membership, RoleBinding, RolePermission
from backend.app.db.report_models import (
    ReportIssue as Issue, ReportIssueEvent as Notice, ReportTransfer as Transfer,
)


def review_version():
    """An objection after a correction concerns the last replacement, not its predecessor."""
    correction = aliased(Notice)
    last = (select(correction.replacement_id)
            .where(correction.issue_id == Issue.id, correction.action == "CORRECTED")
            .order_by(correction.revision.desc()).limit(1).correlate(Issue).scalar_subquery())
    return func.coalesce(last, Issue.version_id)


def mark_disputes(db, data, day):
    """Disclose only whether this exact version and date is currently disputed."""
    if not data:
        return
    reference = review_version()
    flagged = set(db.scalars(
        select(reference).select_from(Issue)
        .join(Notice, (Notice.issue_id == Issue.id) & (Notice.revision == Issue.revision))
        .where(reference.in_([row["versionId"] for row in data]), Issue.period == day,
               Issue.status == "OPEN", Notice.action.in_(("ESCALATED", "OBJECTED")))))
    for row in data:
        row["underReview"] = row["versionId"] in flagged
        if row["underReview"]:
            # The source stays visible for adjudication, never as a verified citation.
            row["citation"] = None


def eligible(db, tenant, department, permission):
    """Both grants must apply in the department being managed."""
    candidate = aliased(User)

    def has(grant):
        return (policy._grant_rows(candidate.id)
                .where(Membership.tenant_id == tenant, Membership.must_change_password.is_(False),
                       RoleBinding.department_id == department, RolePermission.permission == grant)
                .correlate(candidate).exists())

    return select(candidate.id, candidate.display_name).where(has("asset:read"), has(permission))


def handler_chains(db, rows):
    """The chain includes the original author even after an account is disabled."""
    chains = {version.id: [version.author_id] for version in rows}
    for transfer in db.scalars(select(Transfer).where(Transfer.version_id.in_(chains))
                               .order_by(Transfer.version_id, Transfer.revision)):
        chains[transfer.version_id].append(transfer.to_id)
    return chains


def handlers(db, version):
    return handler_chains(db, [version])[version.id]


def notices(db, ids):
    result = defaultdict(list)
    if ids:
        for entry in db.scalars(select(Notice).where(Notice.issue_id.in_(ids))
                                .order_by(Notice.issue_id, Notice.revision)):
            result[entry.issue_id].append(entry)
    return result


def event_data(entry, admin=False):
    data = {"revision": entry.revision, "action": entry.action, "note": entry.note,
            "clause": entry.clause, "review": entry.review,
            "dueDate": entry.due_date.isoformat() if entry.due_date else None,
            "recordedAt": entry.recorded_at.isoformat() + "Z", "resolvedVersionId": entry.replacement_id}
    if admin:
        data.update(actorId=entry.actor_id, recipientId=entry.recipient_id)
    return data
