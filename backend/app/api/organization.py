"""Organization provisioning for the explicitly gated synthetic pilot.

Global bootstrap administrators cannot use legacy APIs in pilot mode. Unit
administrators manage only their own tenant and cannot delegate UNIT_ADMIN.
"""
from uuid import NAMESPACE_URL, uuid4, uuid5
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.api.assets import get_db
from backend.app.api.auth import get_current_user
from backend.app.core import access_policy, account_management, scoped_permissions as policy
from backend.app.core.security import hash_password
from backend.app.db.application_models import AuditLog
from backend.app.db.models import Dataset, User
from backend.app.db.organization_models import (
    Tenant, Department, Membership, ScopedRole, RolePermission, RoleBinding, AssetScope,
)

router = APIRouter(prefix="/api/v1/admin/organization", tags=["organization"])


def platform(user):
    return user.role == "ADMIN"


def guard(db, user, tenant_id=None):
    if not access_policy.scoped_pilot():
        raise HTTPException(403, "Scoped pilot is not enabled")
    if platform(user):
        return
    member = policy.active_membership(db, user.id) if user.role == "SCOPED" else None
    if not member or member.must_change_password or not tenant_id or not policy.allowed_in(db, user.id, tenant_id, "org:manage"):
        raise HTTPException(404, "Organization not found")


def tenant(db, actor, tenant_id):
    guard(db, actor, tenant_id)
    row = db.get(Tenant, tenant_id)
    if not row or row.status != "ENABLED":
        raise HTTPException(404, "Organization not found")
    return row


def department(db, tenant_id, department_id):
    row = db.get(Department, department_id)
    if row is None or row.tenant_id != tenant_id:
        raise HTTPException(404, "Department not found")
    return row


def audit(db, actor, action, target):
    db.add(AuditLog(user_id=actor.id, action=action, target_type="ORGANIZATION", target_id=str(target)))


def commit(db):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Conflicting record") from None


def result(data):
    return {"code": "OK", "data": data}


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Name(Input):
    name: str = Field(min_length=1, max_length=128, pattern=r"\S")


class CreateUser(Input):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    displayName: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=15, max_length=128)


class Password(Input):
    password: str = Field(min_length=15, max_length=128)


class Status(Input):
    status: Literal["ENABLED", "DISABLED"]


class CreateRole(Name):
    code: str = Field(min_length=2, max_length=64, pattern=r"^[A-Z][A-Z0-9_]+$")
    permissions: list[str] = Field(min_length=1, max_length=32)


class Bind(Input):
    userId: int
    roleCode: str
    departmentId: str | None = None


class AssignAsset(Input):
    datasetId: str = Field(min_length=1, max_length=32)
    departmentId: str


@router.get("/context")
def context(actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not access_policy.scoped_pilot():
        return result({"enabled": False, "platform": False, "tenants": []})
    if platform(actor):
        rows = db.scalars(select(Tenant).order_by(Tenant.name)).all()
    else:
        member = policy.active_membership(db, actor.id)
        if not member:
            raise HTTPException(403, "No organization membership")
        guard(db, actor, member.tenant_id)
        rows = [db.get(Tenant, member.tenant_id)]
    return result({"enabled": True, "platform": platform(actor),
                   "tenants": [{"id": r.id, "name": r.name, "status": r.status} for r in rows],
                   "customPermissions": sorted(policy.CUSTOM_PERMISSIONS)})


@router.post("/tenants", status_code=201)
def create_tenant(body: Name, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    guard(db, actor)
    key = str(uuid4())
    db.add(Tenant(id=key, name=body.name))
    try:
        db.flush()
        policy.initialize_roles(db, key)
        audit(db, actor, "TENANT_CREATE", key)
        commit(db)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Conflicting organization") from None
    return result({"id": key})


@router.get("/tenants/{tenant_id}")
def detail(tenant_id: str, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    row = tenant(db, actor, tenant_id)
    deps = db.scalars(select(Department).where(Department.tenant_id == tenant_id).order_by(Department.name))
    users = db.execute(select(User, Membership).join(Membership, Membership.user_id == User.id)
                       .where(Membership.tenant_id == tenant_id).order_by(User.username)).all()
    roles = db.scalars(select(ScopedRole).where(ScopedRole.tenant_id == tenant_id).order_by(ScopedRole.code)).all()
    perms = db.execute(select(RolePermission.role_code, RolePermission.permission)
                       .where(RolePermission.tenant_id == tenant_id)).all()
    bindings = db.scalars(select(RoleBinding).where(RoleBinding.tenant_id == tenant_id)).all()
    scopes = db.scalars(select(AssetScope).where(AssetScope.tenant_id == tenant_id)).all() if platform(actor) else []
    return result({"id": row.id, "name": row.name,
                   "departments": [{"id": d.id, "name": d.name} for d in deps],
                   "users": [{"id": u.id, "username": u.username, "displayName": u.display_name,
                              "status": u.status, "mustChangePassword": m.must_change_password} for u, m in users],
                   "roles": [{"code": r.code, "name": r.name, "kind": r.kind,
                              "permissions": [p for code, p in perms if code == r.code]} for r in roles],
                   "bindings": [{"id": b.id, "userId": b.user_id, "roleCode": b.role_code,
                                 "departmentId": b.department_id} for b in bindings],
                   "assetScopes": [{"datasetId": x.dataset_id, "departmentId": x.department_id} for x in scopes]})


@router.post("/tenants/{tenant_id}/departments", status_code=201)
def create_department(tenant_id: str, body: Name, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tenant(db, actor, tenant_id)
    key = str(uuid4())
    db.add(Department(id=key, tenant_id=tenant_id, name=body.name))
    audit(db, actor, "DEPARTMENT_CREATE", key)
    commit(db)
    return result({"id": key})


@router.post("/tenants/{tenant_id}/users", status_code=201)
def create_user(tenant_id: str, body: CreateUser, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tenant(db, actor, tenant_id)
    try:
        account_management.validate_password(body.password, body.username)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    user = User(username=body.username, display_name=body.displayName, password_hash=hash_password(body.password),
                role="SCOPED", status="ENABLED")
    db.add(user)
    try:
        db.flush()
        db.add(Membership(user_id=user.id, tenant_id=tenant_id, must_change_password=True))
        audit(db, actor, "MANAGED_USER_CREATE", user.id)
        commit(db)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Username already exists") from None
    return result({"id": user.id})


def target_user(db, actor, tenant_id, user_id):
    tenant(db, actor, tenant_id)
    member = db.get(Membership, user_id)
    row = db.get(User, user_id)
    if not member or member.tenant_id != tenant_id or not row or row.role != "SCOPED":
        raise HTTPException(404, "Account not found")
    if not platform(actor) and policy.allowed_in(db, user_id, tenant_id, "org:manage"):
        raise HTTPException(403, "Only platform bootstrap can manage unit administrators")
    return row


@router.post("/tenants/{tenant_id}/users/{user_id}/status")
def user_status(tenant_id: str, user_id: int, body: Status, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    row = target_user(db, actor, tenant_id, user_id)
    if actor.id == row.id:
        raise HTTPException(409, "Cannot disable own account")
    try:
        account_management.set_status(db, row, body.status, actor_id=actor.id)
    except account_management.AccountConflict as exc:
        raise HTTPException(409, str(exc)) from None
    return result({"status": body.status})


@router.post("/tenants/{tenant_id}/users/{user_id}/password")
def reset_password(tenant_id: str, user_id: int, body: Password, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    row = target_user(db, actor, tenant_id, user_id)
    try:
        account_management.replace_password(db, row, body.password, actor_id=actor.id,
                                            previous_hash=row.password_hash, force_change=True)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except account_management.AccountConflict as exc:
        raise HTTPException(409, str(exc)) from None
    return result({"sessionsRevoked": True})


@router.post("/tenants/{tenant_id}/users/{user_id}/revoke")
def revoke_sessions(tenant_id: str, user_id: int, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    row = target_user(db, actor, tenant_id, user_id)
    account_management.revoke_credentials(db, row.id)
    audit(db, actor, "MANAGED_USER_REVOKE", row.id)
    commit(db)
    return result({"sessionsRevoked": True})


@router.post("/tenants/{tenant_id}/roles", status_code=201)
def create_role(tenant_id: str, body: CreateRole, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tenant(db, actor, tenant_id)
    if not set(body.permissions) <= policy.CUSTOM_PERMISSIONS or body.code in policy.BUILTINS:
        raise HTTPException(422, "Invalid custom permissions or reserved role")
    db.add(ScopedRole(tenant_id=tenant_id, code=body.code, name=body.name, kind="CUSTOM"))
    try:
        db.flush()
        db.add_all(RolePermission(tenant_id=tenant_id, role_code=body.code, permission=p) for p in set(body.permissions))
        audit(db, actor, "ROLE_CREATE", tenant_id)
        commit(db)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Role already exists") from None
    return result({"code": body.code})


@router.post("/tenants/{tenant_id}/bindings", status_code=201)
def bind_role(tenant_id: str, body: Bind, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    row = target_user(db, actor, tenant_id, body.userId)
    role = db.get(ScopedRole, (tenant_id, body.roleCode))
    if not role:
        raise HTTPException(404, "Role not found")
    if role.code == "UNIT_ADMIN":
        if not platform(actor) or body.departmentId is not None:
            raise HTTPException(403, "Unit administrator is platform-managed")
    else:
        if not body.departmentId:
            raise HTTPException(422, "Department scope required")
        department(db, tenant_id, body.departmentId)
    existing = db.scalar(select(RoleBinding).where(RoleBinding.tenant_id == tenant_id,
                         RoleBinding.user_id == row.id, RoleBinding.role_code == role.code,
                         RoleBinding.department_id == body.departmentId))
    if existing:
        return result({"id": existing.id})
    key = str(uuid5(NAMESPACE_URL, f"datacontrol:{tenant_id}:{row.id}:{role.code}:{body.departmentId}"))
    db.add(RoleBinding(id=key, user_id=row.id, tenant_id=tenant_id, role_code=role.code, department_id=body.departmentId))
    account_management.revoke_credentials(db, row.id)
    audit(db, actor, "ROLE_BIND", key)
    commit(db)
    return result({"id": key})


@router.delete("/tenants/{tenant_id}/bindings/{binding_id}")
def unbind_role(tenant_id: str, binding_id: str, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tenant(db, actor, tenant_id)
    binding = db.get(RoleBinding, binding_id)
    if not binding or binding.tenant_id != tenant_id:
        raise HTTPException(404, "Binding not found")
    row = target_user(db, actor, tenant_id, binding.user_id)
    if binding.role_code == "UNIT_ADMIN" and not platform(actor):
        raise HTTPException(403, "Unit administrator is platform-managed")
    db.delete(binding)
    account_management.revoke_credentials(db, row.id)
    audit(db, actor, "ROLE_UNBIND", binding_id)
    commit(db)
    return result({"removed": True})


@router.post("/tenants/{tenant_id}/asset-scopes", status_code=201)
def assign_asset(tenant_id: str, body: AssignAsset, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    guard(db, actor)
    tenant(db, actor, tenant_id)
    department(db, tenant_id, body.departmentId)
    if not db.get(Dataset, body.datasetId):
        raise HTTPException(404, "Dataset not found")
    if db.get(AssetScope, body.datasetId):
        raise HTTPException(409, "Dataset already assigned; reassignment requires a reviewed migration")
    db.add(AssetScope(dataset_id=body.datasetId, tenant_id=tenant_id, department_id=body.departmentId))
    audit(db, actor, "DATASET_SCOPE_ASSIGNED", body.datasetId)
    commit(db)
    return result({"assigned": True})
