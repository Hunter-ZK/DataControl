"""Regression for separate browser sessions on a synthetic local instance."""
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.app.core import access_policy, auth_sessions
from backend.app.core.security import hash_password
from backend.app.db.models import User
from backend.app.db.session import SessionLocal
from backend.app.main import app


def test_admin_and_portal_credentials_are_not_interchangeable(monkeypatch):
    monkeypatch.setattr(access_policy, "ENV", "development")
    name = "dual_" + uuid4().hex[:12]
    password = "synthetic-long-secret-123"
    with SessionLocal() as db:
        user = User(username=name, display_name="Synthetic", role="ADMIN",
                    status="ENABLED", password_hash=hash_password(password))
        db.add(user)
        db.commit()
        user_id = user.id
    try:
        portal = TestClient(app, base_url="http://127.0.0.1:5173")
        admin = TestClient(app, base_url="http://127.0.0.1:5174")
        phead = {"Origin": "http://127.0.0.1:5173", "X-DataControl-Client": "browser"}
        ahead = {"Origin": "http://127.0.0.1:5174", "X-DataControl-Client": "browser"}
        body = {"username": name, "password": password, "transport": "cookie"}
        assert portal.post("/api/v1/auth/login", json=body, headers=phead).status_code == 200
        assert portal.get("/api/v1/admin/metadata/overview").status_code == 401
        assert portal.post("/api/v1/admin/auth/login", json=body, headers=phead).status_code == 403
        assert admin.post("/api/v1/admin/auth/login", json=body, headers=ahead).status_code == 200
        token = admin.cookies.get("dc_admin_session")
        assert auth_sessions.token_audience(token) == "admin"
        assert admin.get("/api/v1/admin/auth/me").status_code == 200
        assert admin.get("/api/v1/admin/metadata/overview").status_code == 200
        assert admin.get("/api/v1/admin/audit").status_code == 200
        assert admin.post("/api/v1/admin/auth/logout", headers={**ahead, "Origin": "http://127.0.0.1:5173"}).status_code == 403
        assert admin.get("/api/v1/tables", headers={"Authorization": "Bearer " + token}).status_code == 401
        assert admin.post("/api/v1/admin/auth/logout", headers=ahead).status_code == 200
        assert admin.get("/api/v1/admin/auth/me").status_code == 401
        assert portal.get("/api/v1/auth/me").status_code == 200
        with SessionLocal() as db:
            user = db.get(User, user_id)
            user.role = "USER"
            db.commit()
        assert admin.post("/api/v1/admin/auth/login", json=body, headers=ahead).status_code == 403
    finally:
        with SessionLocal() as db:
            from backend.app.core.account_management import revoke_credentials
            revoke_credentials(db, user_id)
            db.get(User, user_id).status = "DISABLED"
            db.commit()
