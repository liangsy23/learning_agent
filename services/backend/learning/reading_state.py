"""Account-scoped reading position; stored alongside existing personal settings."""
from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from .auth import Db, Principal
from .advice_api import _stored_settings_map, _write_settings_map
from .advice_policy import lock_owner
from .workspace import Source, asset_for, lookup, resolve
from datetime import datetime
import time
from fastapi import HTTPException, Request
from .advice_api import NewGoal, create_goal
from .db import User

router = APIRouter(prefix="/api/workspace")
tools = APIRouter(prefix="/internal/runtime")
class ReadingSource(Source):
    model_config = ConfigDict(extra="ignore")
    start_ms: int | None = Field(default=None, ge=0)
    note_id: str | None = Field(default=None, pattern=r"^[0-9a-f-]{36}$")
    name: str = Field(default="", max_length=240)
    course: str = Field(default="", max_length=120)
class ReadingState(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: ReadingSource
    title: str = Field(default="", max_length=240)
    position: int = Field(default=0, ge=0, le=10000000)

@router.get("/reading-state")
def get_state(user: Principal, db: Db):
    return _stored_settings_map(db, user.id).get("reading_state")

@router.put("/reading-state")
def put_state(body: ReadingState, user: Principal, db: Db):
    source=body.source
    if source.note_id:
        lookup(db,user.id,source.note_id)
    elif source.asset_id:
        asset_for(db,user.id,source.asset_id)
    else:
        resolve(db,user.id,source)
    lock_owner(db,user.id)
    data=_stored_settings_map(db,user.id)
    item=body.model_dump(mode="json",exclude_none=True)
    # An automatic reopen of a saved page is not new evidence. Ignore cosmetic
    # client labels and track the last actual location change separately.
    def location(value):
        s = value.get("source") or {}
        return tuple(s.get(k) for k in ("asset_id", "page", "note_id", "recording_id", "segment"))
    if location(data.get("reading_state") or {}) != location(item):
        data["reading_changed_at"] = int(time.time())
    kind = "note" if source.note_id else "recording" if source.recording_id else "material"
    data["reading_recent"] = {**data.get("reading_recent",{}), kind:item["source"]}
    data["reading_state"]=item
    _write_settings_map(db,user.id,data)
    db.commit()
    return data["reading_state"]

class ReminderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1,max_length=160)
    when: datetime

@tools.post("/reminders")
def set_reminder(body: ReminderRequest, request: Request, db: Db):
    from .learning_tools import runtime_owner
    owner=runtime_owner(request,db)
    if body.when.tzinfo is None:
        raise HTTPException(422,"提醒时间需要包含时区")
    when=int(body.when.timestamp())
    lock_owner(db,owner)
    existing=next((g for g in _stored_settings_map(db,owner).get("goals",[]) if g.get("title")==body.title.strip() and g.get("remind_at")==when and not g.get("completed")),None)
    goal=existing or create_goal(NewGoal(title=body.title,remind_at=when),db.get(User,owner),db)
    return {"subject":owner,"reminder":goal}
