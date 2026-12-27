"""Organization-owned metadata declarations and one-hop Agent exploration."""
from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import Field

from backend.app.api import organization as org
from backend.app.api.scoped_reports import Actor, DB, ID, Limit, Offset
from backend.app.core import agent_evidence, metadata_contracts as contracts

router = APIRouter(tags=["metadata-contracts"])
ADMIN = "/api/v1/admin/organization/tenants/{tenant_id}/metadata-contracts/{department_id}"
READ = "/api/v1/scoped/agent/contracts"


class Decision(org.Input):
    ids: list[ID] = Field(min_length=1, max_length=20)
    action: Literal["approve", "reject", "revoke"]


def authorize(db, actor, tenant, department, *, write=False):
    if write:
        contracts.require_enabled()
    org.tenant(db, actor, tenant, write=write)
    org.department(db, tenant, department)


@router.get(ADMIN)
def overview(tenant_id: ID, department_id: ID, actor: Actor, db: DB,
             datasetId: ID | None = None, targetId: ID | None = None):
    authorize(db, actor, tenant_id, department_id)
    if not contracts.enabled():
        return org.result({"enabled": False})
    return org.result(contracts.manage(db, actor.id, tenant_id, department_id, datasetId, targetId))


def _propose(db, actor, tenant, department, body, kind):
    authorize(db, actor, tenant, department, write=True)
    row = contracts.submit(db, tenant, department, actor.id, body, kind)
    org.audit(db, actor, "METADATA_" + kind.upper() + "_PROPOSE", row.id, tenant)
    receipt = dict(id=row.id, version=row.version, status=row.status)
    org.commit(db)
    return org.result(receipt)


@router.post(ADMIN + "/datasets")
def dataset(tenant_id: ID, department_id: ID, body: contracts.DatasetSpec, actor: Actor, db: DB):
    return _propose(db, actor, tenant_id, department_id, body, "dataset")


@router.post(ADMIN + "/joins")
def join(tenant_id: ID, department_id: ID, body: contracts.JoinSpec, actor: Actor, db: DB):
    return _propose(db, actor, tenant_id, department_id, body, "join")


@router.post(ADMIN + "/templates")
def template(tenant_id: ID, department_id: ID, body: contracts.JoinSpec, actor: Actor, db: DB):
    # This entry accepts only a structural projection. The host must not transmit
    # SQL text, literals, result rows, customer data or execution configuration.
    return _propose(db, actor, tenant_id, department_id, body, "template")


@router.post(ADMIN + "/decisions")
def decide(tenant_id: ID, department_id: ID, body: Decision, actor: Actor, db: DB):
    authorize(db, actor, tenant_id, department_id, write=True)
    contracts.decide(db, tenant_id, department_id, actor.id, body.ids, body.action)
    for key in body.ids:
        org.audit(db, actor, "METADATA_CONTRACT_" + body.action.upper(), key, tenant_id)
    org.commit(db)
    return org.result({"ids": body.ids})


@router.get(READ)
def browse(period: date, actor: Actor, db: DB, q: str = "", offset: Offset = 0, limit: Limit = 50):
    contracts.require_enabled()
    ticket = agent_evidence.issue(db, actor, "lineage")
    if len(q) > 128:
        raise HTTPException(422, "请缩短检索词。")
    term = agent_evidence.clean(q).strip().casefold()
    rows = contracts.for_ticket(db, ticket, period).ordered()
    if term:
        rows = [r for r in rows if any(term in r[key].casefold() for key in ("datasetId", "tableName", "bizName"))]
    end = offset + limit
    return ticket.deliver(db, actor, dict(code="OK", data=rows[offset:end], total=len(rows),
                                          nextOffset=end if end < len(rows) else None))


@router.get(READ + "/{dataset_id}")
def detail(dataset_id: contracts.ObjectId, period: date, actor: Actor, db: DB):
    contracts.require_enabled()
    ticket = agent_evidence.issue(db, actor, "lineage")
    return ticket.deliver(db, actor, org.result(contracts.explore(db, ticket, dataset_id, period)))
