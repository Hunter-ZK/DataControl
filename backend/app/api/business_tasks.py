"""Authenticated business task endpoints. Worker claims are internal only."""
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select

from backend.app.agent import business_tasks as tasks
from backend.app.api.auth import get_current_user
from backend.app.db.application_models import AgentBusinessTask
from backend.app.db.models import User
from backend.app.db.session import SessionLocal

router = APIRouter(prefix="/api/v1/agent/tasks", tags=["business-tasks"])


class TaskNew(BaseModel):
    requestKey: UUID
    question: str = Field(min_length=2, max_length=4000)
    taskType: Literal["general", "extraction"] = "general"


class TaskDecision(BaseModel):
    version: int = Field(ge=1)
    kind: Literal["clarify", "revise", "approve", "cancel"]
    note: str = Field(min_length=1, max_length=2000)
    artifactId: UUID | None = None


@router.post("")
def create(body: TaskNew, user: User = Depends(get_current_user)):
    with SessionLocal() as db:
        row = tasks.create(db, user.id, str(body.requestKey), body.question, body.taskType)
        return {"code": "OK", "data": tasks.serialize(db, row, detail=True)}


@router.get("")
def list_owned(user: User = Depends(get_current_user)):
    with SessionLocal() as db:
        rows = db.scalars(select(AgentBusinessTask).where(AgentBusinessTask.user_id == user.id)
                          .order_by(AgentBusinessTask.updated_at.desc()).limit(80)).all()
        return {"code": "OK", "data": [tasks.serialize(db, row) for row in rows]}


@router.get("/{task_id}")
def get(task_id: UUID, user: User = Depends(get_current_user)):
    with SessionLocal() as db:
        return {"code": "OK", "data": tasks.serialize(db, tasks.owned(db, user.id, str(task_id)), detail=True)}


@router.post("/{task_id}/decisions")
def decide(task_id: UUID, body: TaskDecision, user: User = Depends(get_current_user)):
    with SessionLocal() as db:
        row = tasks.decide(db, user.id, str(task_id), body.version, body.kind, body.note,
                           str(body.artifactId) if body.artifactId else None)
        return {"code": "OK", "data": tasks.serialize(db, row, detail=True)}
