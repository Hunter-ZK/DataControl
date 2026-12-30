"""Private scoped work. No browser route for claiming or publishing worker results."""
from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

from backend.app.api.assets import get_db
from backend.app.api.auth import get_current_user
from backend.app.core import work_queue
from backend.app.db.models import User

router = APIRouter(prefix="/api/v1/scoped/work", tags=["scoped-work"])
PhysicalField = Annotated[str, Field(min_length=1, max_length=128)]


class Inputs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    requestKey: UUID
    fields: list[PhysicalField] = Field(default_factory=list, max_length=32)
    sqlBefore: str | None = Field(default=None, max_length=4000)
    sqlAfter: str | None = Field(default=None, max_length=4000)

    @model_validator(mode="after")
    def safe_text(self):
        if any(isinstance(value, str) and "\x00" in value
               for value in [*self.__dict__.values(), *self.fields]):
            raise ValueError("请去除不可见空字符。")
        return self


class NewWork(Inputs):
    datasetId: str = Field(min_length=1, max_length=32)
    kind: Literal["extraction", "sql_diff"]
    question: str = Field(min_length=2, max_length=500)
    itemId: str | None = Field(default=None, min_length=1, max_length=36)
    period: date | None = None

    @model_validator(mode="after")
    def paired(self):
        if bool(self.itemId) != bool(self.period):
            raise ValueError("表项与统计日必须一起提供。")
        return self


class Decision(Inputs):
    version: int = Field(ge=1)
    action: Literal["revise", "approve", "cancel", "retry"]
    note: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def limit_changes(self):
        if self.action != "revise" and (self.fields or self.sqlBefore or self.sqlAfter):
            raise ValueError("仅修订操作可更改输入。")
        return self


def envelope(data):
    return {"code": "OK", "data": data}


@router.get("")
def list_owned(limit: int = Query(30, ge=1, le=50), offset: int = Query(0, ge=0, le=100_000),
               user: User = Depends(get_current_user), db: Session = Depends(get_db), reminders: bool = False,
               bucket: Literal["all", "active", "todo", "done", "cancelled"] | None = None,
               kind: Literal["extraction", "sql_diff"] | None = None):
    if not reminders and (bucket or kind):
        return work_queue.history_page(db, user, bucket or "all", kind, limit, offset)
    return envelope(work_queue.list_tasks(db, user, limit, offset, reminders=reminders))


@router.post("", status_code=201)
def create(body: NewWork, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return envelope(work_queue.submit(db, user, body.model_dump(mode="json", exclude_none=True)))


@router.get("/{task_id}")
def read(task_id: UUID, after: int = Query(0, ge=0, le=2_147_483_647),
         user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return envelope(work_queue.get(db, user, str(task_id), after))


@router.post("/{task_id}/decisions")
def decide(task_id: UUID, body: Decision, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return envelope(work_queue.decide(db, user, str(task_id), body.model_dump(mode="json", exclude_none=True)))
