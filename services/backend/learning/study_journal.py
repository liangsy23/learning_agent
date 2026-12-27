"""Personal study snapshots and append-only corrections, separate from original evidence."""
import json
import re
import time
from typing import Annotated, Literal
from uuid import UUID, uuid4

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .auth import Db, Principal
from .classroom_schema import field, recordings, table
from .workspace import asset_for

router = APIRouter(prefix="/api/workspace")
sessions = table("study_checkpoints",
    sa.Column("asset", sa.ForeignKey("assets.id", ondelete="CASCADE"), nullable=False),
    field("revision", sa.Integer), field("updated", sa.BigInteger), field("state", sa.JSON))
edits = table("study_corrections",
    sa.Column("asset", sa.ForeignKey("assets.id", ondelete="CASCADE")),
    sa.Column("recording", sa.ForeignKey("recordings.id", ondelete="CASCADE")),
    field("position", sa.Integer), field("kind", sa.String(32)), field("original", sa.Text),
    field("revision", sa.Text), field("created", sa.BigInteger))


def limited(answer, level):
    if level == "完整讲解":
        return answer
    first = re.split(r"(?<=[。！？])|\n", answer.strip(), maxsplit=1)[0].strip()
    fallback = {
        "检查思路": "先对照题设，检查你的第一步是否用到了全部已知条件。",
        "指出疑点": "请检查从上一步到当前这一步时，是否有符号或条件发生改变。",
        "只给提示": "把你的结果放回题目的条件里，哪一条最容易核对？",
        "补一步": "下一步先将已知条件换成相同的单位或记号，再列出关系式。",
    }
    if level == "只给提示" and (not first.endswith(("？", "?")) or re.search("是指|应选|应该是|等于|应为", first)):
        return fallback[level]
    if (not first or len(first) > 155 or re.search(r"答案|正确选项|选[择项]?\s*[A-D]|最终|故选|所以|因此|应为|结果为", first)
            or (level != "补一步" and re.search(r"[=＝]|\b[A-D]\b", first))
            or (level == "只给提示" and re.search(r"\d", first))):
        return fallback.get(level, "请先核对题目中的条件。")
    return first


def now():
    return time.time_ns() // 1_000_000


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Stroke(Input):
    tool: Literal["pen", "arrow", "erase", "rect", "lasso"]
    points: list[tuple[Annotated[float, Field(ge=0, le=1)], Annotated[float, Field(ge=0, le=1)]]] = Field(min_length=1, max_length=32000)
    # Older clients sent geometry only. Width is a fraction of the unscaled page width.
    id: str | None = Field(default=None, pattern=r"^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$")
    color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    width: float | None = Field(default=None, ge=0.0005, le=0.1, strict=True)


class State(Input):
    asset: UUID
    page: int = Field(ge=1, le=100000)
    image: str = Field(max_length=2800000)
    draft: str = Field(default="", max_length=1500)
    thought: str = Field(default="", max_length=2000)
    level: Literal["检查思路","指出疑点","只给提示","补一步","完整讲解"]
    turns: list[dict] = Field(max_length=120)
    events: list[dict] = Field(max_length=300)
    strokes: list[Stroke] = Field(max_length=5000)
    selection: Stroke | None = None
    revision: int = Field(ge=0, le=2_147_483_646)


@router.put("/checkpoints/{key}")
def save(key: UUID, body: State, user: Principal, db: Db):
    from .visual_study import crop_data
    asset = asset_for(db, user.id, body.asset)
    state = body.model_dump(mode="json", exclude={"revision", "asset"}, exclude_none=True)
    if any(not isinstance(t.get("answer"), str) or not isinstance(t.get("question"), str)
           or type(t.get("seconds")) not in (float, int) for t in body.turns):
        raise HTTPException(422, "问答格式错误")
    if any(not isinstance(e.get("text"), str) or not isinstance(e.get("kind"), str)
           or not isinstance(e.get("at"), int) for e in body.events):
        raise HTTPException(422, "记录格式错误")
    state["image"] = crop_data(body.image)
    # Account for the sanitized PNG size, so the restored snapshot can be saved again.
    if len(json.dumps(state, ensure_ascii=False).encode()) > 5_000_000:
        raise HTTPException(413, "现场过大，请缩小圈选范围或分段保存。")
    values = dict(state=state, updated=now(), revision=body.revision+1)
    if not body.revision:
        from sqlalchemy.dialects.postgresql import insert
        result = db.execute(insert(sessions).values(id=str(key), owner=user.id, asset=asset.id, **values)
                            .on_conflict_do_nothing().returning(sessions.c.id))
    else:
        result = db.execute(sessions.update().where(sessions.c.id == str(key), sessions.c.owner == user.id,
                            sessions.c.asset == asset.id, sessions.c.revision == body.revision)
                            .values(**values).returning(sessions.c.id))
    if not result.scalar():
        raise HTTPException(409, "其他设备已更新，请从学习页重新打开或另存。")
    db.commit()
    return {"revision": values["revision"], "updated": values["updated"]}


@router.get("/checkpoints")
def recent(user: Principal, db: Db):
    c = sessions.c
    return [dict(r) for r in db.execute(sa.select(c.id, c.asset, c.updated, c.revision,
        c.state["page"].as_integer().label("page"), c.state["level"].as_string().label("level"))
        .where(c.owner == user.id).order_by(c.updated.desc()).limit(12)).mappings()]


@router.get("/checkpoints/{key}")
def load(key: UUID, user: Principal, db: Db):
    row = db.execute(sa.select(sessions).where(sessions.c.id == str(key), sessions.c.owner == user.id)).mappings().first()
    if not row:
        raise HTTPException(404, "找不到这份学习现场")
    asset_for(db, user.id, row.asset)
    return dict(row.state, id=row.id, asset=row.asset, revision=row.revision, updated=row.updated)


@router.delete("/checkpoints/{key}", status_code=204)
def remove(key: UUID, revision: int, user: Principal, db: Db):
    deleted = db.execute(sessions.delete().where(sessions.c.id == str(key),
        sessions.c.owner == user.id, sessions.c.revision == revision))
    if not deleted.rowcount:
        raise HTTPException(409, "现场有变化，请刷新后重试。")
    db.commit()


class Correction(Input):
    kind: Literal["公式识别","课堂转写","概念理解","教材符号","教师要求"]
    original: str = Field(min_length=1, max_length=4000)
    revision: str = Field(min_length=1, max_length=4000)


def scope(db, owner, source, key, position):
    if source == "page" and 0 < position <= 100000:
        asset_for(db, owner, key)
        return {"asset": str(key)}
    if source == "recording" and position >= 0:
        row = db.execute(sa.select(recordings).where(recordings.c.id == str(key), recordings.c.owner == owner)).mappings().first()
        if row and position < len(row.segments or []):
            return {"recording": str(key)}
    raise HTTPException(404, "找不到对应原始材料。")


def history(db, owner, source, key, position):
    c = edits.c
    column = c.asset if source == "page" else c.recording
    return [dict(row) for row in db.execute(sa.select(c.kind, c.original, c.revision, c.created)
        .where(c.owner == owner, column == str(key), c.position == position)
        .order_by(c.created.desc(), c.id.desc()).limit(60)).mappings()]


def context(db, owner, source, key, position):
    current = {}
    for item in history(db, owner, source, key, position):
        current.setdefault((item["kind"], item["original"]), item["revision"])
    return "\n".join(f"{k}：{old[:160]} → {value[:320]}" for (k, old), value in current.items())[:1200]


@router.get("/corrections/{source}/{key}/{position}")
def corrections(source: str, key: UUID, position: int, user: Principal, db: Db):
    scope(db, user.id, source, key, position)
    return history(db, user.id, source, key, position)


@router.post("/corrections/{source}/{key}/{position}")
def correct(source: str, key: UUID, position: int, body: Correction, user: Principal, db: Db):
    location = scope(db, user.id, source, key, position)
    old, new = body.original.strip(), body.revision.strip()
    if not old or not new or old == new:
        raise HTTPException(422, "请保留原文并写下不同的修订内容。")
    db.execute(edits.insert().values(id=str(uuid4()), owner=user.id, **location, position=position,
               kind=body.kind, original=old, revision=new, created=now()))
    db.commit()
    return history(db, user.id, source, key, position)
