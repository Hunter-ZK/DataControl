"""Classification and reconciliation of assigned metadata, under the tenant writer lock."""
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query
from pydantic import Field, model_validator
from sqlalchemy import func, or_, select

from backend.app.api.organization import audit, commit, lock_tenant
from backend.app.api.scoped_assets import scope
from backend.app.api.scoped_reports import Actor, DB, Input
from backend.app.core import agent_evidence, inventory_history as history, scoped_permissions as policy
from backend.app.db.inventory_models import InventoryPoint as Point
from backend.app.db.models import Catalog, Dataset
from backend.app.db.organization_models import AssetScope, Department

router = APIRouter(prefix="/api/v1/admin/organization/inventory", tags=["inventory-maintenance"])


class Target(Input):
    departmentId: str = Field(min_length=1, max_length=36)


class Move(Target):
    datasetId: str = Field(min_length=1, max_length=32)
    previous: str = Field(min_length=1, max_length=64)
    revision: int = Field(ge=0)
    destination: str | None = Field(default=None, min_length=1, max_length=64)
    newName: str | None = Field(default=None, min_length=2, max_length=48,
                                pattern=r"^[\u4e00-\u9fffa-zA-Z0-9（）()· _-]+$")

    @model_validator(mode="after")
    def one_target(self):
        if bool(self.destination) == bool(self.newName):
            raise ValueError("选择已有业务目录，或填写新业务名称。")
        return self


def _allowed(db, actor, department=None, write=False):
    tenant = scope(db, actor).tenant_id
    if write:
        lock_tenant(db, actor, tenant)
        if scope(db, actor).tenant_id != tenant:
            raise HTTPException(409, "组织已变更，请刷新。")
    permitted = policy.inventory_departments(db, actor.id)
    if not permitted or (department and department not in permitted):
        raise HTTPException(403, "需要同一部门的资产读取和维护权限。")
    return tenant, permitted


def _tables(tenant, department):
    return (select(Dataset).join(AssetScope, AssetScope.dataset_id == Dataset.asset_id)
            .where(Dataset.owner_tenant_id == tenant, AssetScope.tenant_id == tenant,
                   AssetScope.department_id == department))


def _catalogs(db, tenant, department):
    # Historical labels are usable only if their table remains assigned to this department.
    active = _tables(tenant, department).with_only_columns(Dataset.catalog_code)
    historical = select(Point.catalog_code).where(
        Point.tenant_id == tenant, Point.department_id == department,
        Point.dataset_id.in_(_tables(tenant, department).with_only_columns(Dataset.asset_id)))
    return {row.catalog_code: history._label(row.catalog_code, row.catalog_name)
            for row in db.scalars(select(Catalog).where(Catalog.catalog_code.in_(active.union(historical)))
                                  .order_by(Catalog.catalog_name))}


@router.get("")
def directory(actor: Actor, db: DB, departmentId: Annotated[str | None, Query(min_length=1, max_length=36)] = None,
              q: Annotated[str, Query(max_length=128)] = "", offset: Annotated[int, Query(ge=0)] = 0):
    tenant, allowed = _allowed(db, actor, departmentId)
    departments = [dict(id=r.id, name=r.name) for r in db.scalars(select(Department).where(
        Department.tenant_id == tenant, Department.id.in_(allowed)).order_by(Department.name))]
    dept = departmentId or departments[0]["id"]
    at = (select(Point.dataset_id, func.max(Point.revision).label("revision"), func.max(Point.stamp).label("stamp"))
          .where(Point.department_id == dept, Point.tenant_id == tenant).group_by(Point.dataset_id).subquery())
    stmt = (_tables(tenant, dept).outerjoin(at, at.c.dataset_id == Dataset.asset_id)
            .with_only_columns(Dataset.asset_id, Dataset.table_name, Dataset.biz_name, Dataset.catalog_code,
                               Dataset.status, at.c.revision, at.c.stamp))
    if q.strip():
        stmt = stmt.where(or_(Dataset.table_name.icontains(q.strip(), autoescape=True),
                              Dataset.biz_name.icontains(q.strip(), autoescape=True)))
    rows = db.execute(stmt.order_by(Dataset.table_name, Dataset.asset_id).offset(offset).limit(21)).all()
    items = [dict(id=r.asset_id, tableName=r.table_name, bizName=r.biz_name, status=r.status,
                  catalog=r.catalog_code, revision=r.revision or 0, at=r.stamp.isoformat() + "Z" if r.stamp else None)
             for r in rows[:20]]
    return {"code": "OK", "data": dict(departments=departments, departmentId=dept,
                                       catalogs=_catalogs(db, tenant, dept), items=items, more=len(rows) > 20)}


@router.post("/classify")
def classify(body: Move, actor: Actor, db: DB):
    dept = body.departmentId
    tenant, _ = _allowed(db, actor, dept, write=True)
    row = db.scalar(_tables(tenant, dept).where(Dataset.asset_id == body.datasetId, Dataset.status == "ONLINE")
                    .with_for_update().execution_options(populate_existing=True))
    if not row:
        raise HTTPException(404, "当前部门没有该在线表。")
    version = db.scalar(select(func.max(Point.revision)).where(
        Point.dataset_id == row.asset_id, Point.department_id == dept, Point.tenant_id == tenant)) or 0
    if row.catalog_code != body.previous or body.revision != version:
        raise HTTPException(409, "目录或表版本已变化，请刷新后重新核对。")
    catalogs = _catalogs(db, tenant, dept)
    if body.destination:
        if body.destination not in catalogs or body.destination.startswith("dict_") or body.destination == "PILOT":
            raise HTTPException(404, "当前部门没有该业务目录。")
        if row.catalog_code == body.destination:
            raise HTTPException(422, "请选择不同的业务目录。")
        code = body.destination
    else:
        agent_evidence.clean(body.newName)
        if body.newName in {*catalogs.values(), "组织核准字典", "合成验收数据"}:
            raise HTTPException(409, "该部门已有同名目录，或名称属于导入来源。")
        code = "biz_" + uuid4().hex
        db.add(Catalog(catalog_code=code, catalog_name=body.newName))
        db.flush()
    history.record(db, [row.asset_id], "baseline")
    row.catalog_code = code
    history.record(db, [row.asset_id], "move")
    audit(db, actor, "INVENTORY_MOVE", row.asset_id, tenant)
    commit(db)
    return {"code": "OK", "data": {"catalog": code}}


@router.post("/reconcile")
def reconcile(body: Target, actor: Actor, db: DB):
    dept = body.departmentId
    tenant, _ = _allowed(db, actor, dept, write=True)
    ids = db.scalars(_tables(tenant, dept).with_only_columns(Dataset.asset_id)).all()
    recorded = history.record(db, ids, "baseline")
    audit(db, actor, "INVENTORY_RECONCILE", dept, tenant)
    commit(db)
    return {"code": "OK", "data": {"checked": len(ids), "recorded": recorded}}
