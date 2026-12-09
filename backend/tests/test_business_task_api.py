from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from backend.app.api import business_tasks as api
from backend.app.api.auth import get_current_user
from backend.app.db.models import User
from backend.tests.test_business_tasks import db as task_db  # noqa: F401


def test_authenticated_task_api_enforces_ownership_and_version(task_db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(api, "SessionLocal", sessionmaker(task_db.get_bind(), expire_on_commit=False))
    app = FastAPI()
    app.include_router(api.router)
    owner = 1
    app.dependency_overrides[get_current_user] = lambda: User(id=owner, username="test")
    with TestClient(app) as client:
        path = "/api/v1/agent/tasks"
        payload = {"requestKey": str(uuid4()), "question": "synthetic business task"}
        first = client.post(path, json=payload)
        assert first.status_code == 200
        task = first.json()["data"]
        assert client.post(path, json=payload).json()["data"]["id"] == task["id"]
        owner = 2
        assert client.get(path).json()["data"] == []
        assert client.get(path + "/" + task["id"]).status_code == 404
        decision = {"version": task["version"], "kind": "cancel", "note": "stop"}
        url = path + "/" + task["id"] + "/decisions"
        assert client.post(url, json=decision).status_code == 404
        owner = 1
        stale = {**decision, "version": task["version"] + 1}
        assert client.post(url, json=stale).status_code == 409
        assert client.post(url, json=decision).json()["data"]["status"] == "cancelled"
        assert client.post(url, json=decision).status_code == 409
