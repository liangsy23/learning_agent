"""Owner-only controls. Editing an interpretation never edits an answer or a native grade."""
import time
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from . import agent_recall, attempt_evidence as evidence
from .advice_api import _stored_settings_map, _write_settings_map
from .advice_policy import lock_owner
from .auth import Db, Principal
from .evidence_schema import changes
from .study_progress import restricted

router = APIRouter(prefix="/api/assistant/evidence")


class Switch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = Field(strict=True)


class Edit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=0, strict=True)
    kind: Literal["guess", "hint", "solution", "disputed", "withdraw", "clear"] | None = None
    timing: Literal["before", "after", "unknown"] = "unknown"
    pinned: bool | None = Field(default=None, strict=True)


def state(db, owner):
    return dict(available=agent_recall.enabled(), enabled=evidence.enabled(db, owner),
                restricted=restricted(db, owner, int(time.time())))


@router.get("")
def history(user: Principal, db: Db, offset: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=80),
            pinned: bool = False):
    rows = evidence.evidence_for(db, user.id, include_withdrawn=not pinned)
    if pinned:
        rows = [r for r in rows if r["pinned"]]
    return {**state(db, user.id), "items":rows[offset:offset+limit], "total":len(rows)}


@router.put("/settings")
def toggle(body: Switch, user: Principal, db: Db):
    if body.enabled and not agent_recall.enabled():
        raise HTTPException(409, "当前服务未开放个人历史。")
    lock_owner(db, user.id)
    data = _stored_settings_map(db, user.id)
    data["personal_history"] = body.enabled
    _write_settings_map(db, user.id, data)
    db.commit()
    return state(db, user.id)


def owned(db, owner, key, *, include_withdrawn=False):
    items = evidence.evidence_for(db, owner, key=key, include_withdrawn=include_withdrawn)
    if not items:
        raise HTTPException(404, "这条证据已不可用。")
    return items[0]


@router.get("/{key}")
def show(key: str, user: Principal, db: Db):
    return owned(db, user.id, key)


@router.patch("/{key}")
def edit(key: str, body: Edit, user: Principal, db: Db):
    lock_owner(db, user.id)
    current = owned(db, user.id, key, include_withdrawn=True)
    pinned = current["pinned"] if body.pinned is None else body.pinned
    if pinned and not current["pinned"] and not current["source"].get("asset_id"):
        raise HTTPException(422, "这份记录没有可收藏的原页。")
    prior = db.execute(select(changes).where(changes.c.owner == user.id,
                                             changes.c.evidence_id == key)).mappings().first()
    change = prior.correction if prior else {}
    same = body.kind is None or (change.get("kind"), change.get("timing")) == (body.kind, body.timing)
    if same and pinned == current["pinned"]:
        return current
    if body.revision != current["revision"]:
        raise HTTPException(409, "这条说明已改变，请刷新。")
    stamp = time.time_ns() // 1_000_000
    if body.kind is not None:
        change = dict(kind=body.kind, timing=body.timing, at=stamp)
    values = dict(revision=body.revision+1, pinned=pinned, correction=change, at_ms=stamp)
    db.execute(insert(changes).values(owner=user.id, evidence_id=key, **values)
               .on_conflict_do_update(index_elements=[changes.c.owner, changes.c.evidence_id], set_=values))
    result = owned(db, user.id, key, include_withdrawn=True)
    db.commit()
    return result
