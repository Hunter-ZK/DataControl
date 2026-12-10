"""Minimal scoped dataset/column read path; no legacy search/index reuse."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.api.assets import get_db
from backend.app.api.auth import get_current_user
from backend.app.core import access_policy, scoped_permissions as policy
from backend.app.db.models import Column, Dataset, User
from backend.app.db.organization_models import AssetScope

router = APIRouter(prefix="/api/v1/scoped", tags=["scoped-assets"])


def scope(db, user):
    if not access_policy.scoped_pilot() or user.role != "SCOPED":
        raise HTTPException(403, "Scoped pilot membership required")
    member = policy.active_membership(db, user.id)
    if not member or member.must_change_password:
        raise HTTPException(403, "Active membership and password change required")
    departments = policy.departments_for(db, user.id, "asset:read")
    return member, departments


def query(db, user):
    member, departments = scope(db, user)
    return (select(Dataset).join(AssetScope, AssetScope.dataset_id == Dataset.asset_id)
            .where(AssetScope.tenant_id == member.tenant_id, AssetScope.department_id.in_(departments)))


def payload(row):
    return {"assetId": row.asset_id, "tableName": row.table_name, "bizName": row.biz_name,
            "description": row.biz_definition, "layerCode": row.layer_code, "status": row.status}


@router.get("/datasets")
def datasets(q: str = Query("", max_length=128), limit: int = Query(50, ge=1, le=100),
             offset: int = Query(0, ge=0), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = query(db, user)
    if q:
        stmt = stmt.where(Dataset.table_name.contains(q, autoescape=True) | Dataset.biz_name.contains(q, autoescape=True))
    rows = db.scalars(stmt.order_by(Dataset.asset_id).offset(offset).limit(limit)).all()
    return {"code": "OK", "data": [payload(r) for r in rows]}


@router.get("/datasets/{asset_id}")
def dataset(asset_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    row = db.scalar(query(db, user).where(Dataset.asset_id == asset_id))
    if not row:
        raise HTTPException(404, "Asset not found")
    columns = db.scalars(select(Column).where(Column.dataset_id == asset_id).order_by(Column.ordinal_no)).all()
    return {"code": "OK", "data": {**payload(row), "columns": [
        {"assetId": c.asset_id, "columnName": c.column_name, "cnName": c.cn_name,
         "dataType": c.data_type, "description": c.biz_definition} for c in columns]}}


@router.get("/permissions")
def permissions(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    member, _ = scope(db, user)
    return {"code": "OK", "data": {"tenantId": member.tenant_id, "grants": [
        {"departmentId": d, "permission": p, "implemented": p == "asset:read"}
        for d, p in sorted(set(policy.grants(db, user.id)), key=lambda x: (x[0] or "", x[1]))
    ]}}
