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
from .db import User, Asset
from sqlalchemy import select, func
import re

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

def _history(data):
    # Migrate the previous single location and per-kind markers lazily. History
    # stores locators only. Never duplicate notes or reader selections here.
    current = data.get("reading_state")
    candidates = [*data.get("reading_history", []), current]
    candidates.extend({"source": s} for s in (data.get("reading_recent") or {}).values())
    seen = set()
    for row in candidates:
        source = (row or {}).get("source") or {}
        key = source.get("note_id") or source.get("asset_id") or source.get("recording_id")
        if key and key not in seen:
            seen.add(key)
            yield row
        if len(seen) >= 10:
            break


def cover_label(name: str, first: str) -> str | None:
    """Only substitute a heading for opaque filenames, never rename the file."""
    stem = re.sub(r"\.(pdf|pptx?)$", "", name, flags=re.I)
    if stem == name:
        return None
    clean = re.sub(r"^\d{7,}[_-](?=[\u4e00-\u9fff])", "", stem)
    if clean != stem:
        return re.sub(r"_p\d+$", "", clean, flags=re.I)
    if not re.fullmatch(r"[\d \t()（）上下中._-]+", stem):
        return None
    found = re.match(r"^([\w\u4e00-\u9fff·/]{4,21})(?:\s|$)", first.strip())
    if found and len(re.findall(r"[\u4e00-\u9fff]", found[1])) >= 3 and not re.search(
            r"学院|大学|课程组|主讲|教师|版权所有|目录|出版社|^[这本该在请]|学校", found[1]):
        return found[1]
    return None


def with_headings(db, owner, rows):
    from .library_schema import pages, documents
    from .library_index import ready
    def aid(row):
        source = row.get("source") or {}
        if not (source.get("note_id") or source.get("recording_id")):
            return source.get("asset_id")
    ids = {aid(row) for row in rows} - {None}
    if not ids:
        return rows
    candidates = db.execute(select(Asset.id, Asset.name, func.left(pages.c.body, 72))
        .join(pages, pages.c.asset_id == Asset.id).join(documents, documents.c.asset_id == Asset.id)
        .where(Asset.owner == owner, Asset.id.in_(ids), ~Asset.internal_snapshot, pages.c.page == 1, ready()))
    titles = {key: cover_label(name, body) for key, name, body in candidates}
    return [dict(row, heading=titles[aid(row)]) if titles.get(aid(row)) else row for row in rows]


@router.get("/reading-state")
def get_state(user: Principal, db: Db, history: bool = False):
    data = _stored_settings_map(db, user.id)
    current = data.get("reading_state")
    if not history or not current:
        return current
    return {**current, "history": with_headings(db, user.id, list(_history(data)))}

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
    data["reading_history"] = list(_history({
        **data, "reading_history": [dict(item, at_ms=int(time.time()*1000)), *data.get("reading_history", [])]
    }))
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
