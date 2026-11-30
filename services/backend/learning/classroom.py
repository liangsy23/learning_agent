import hashlib
import os
from datetime import timedelta
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from .advice_policy import invalidate, lock_owner
from .advice_schema import schedule as lessons
from .auth import Db, Principal
from .classroom_schema import courses, personal_evidence, recordings, terms
from .db import Asset
from .timetable import Schedule, Slot, csv_schedules

router = APIRouter(prefix="/api/classroom")
audio = Path(os.environ["FILE_ROOT"]) / "recordings"
audio.mkdir(exist_ok=True, parents=True)
chunk_limit = 1024 * 1024


def owned(db, table, key, owner, lock=False):
    stmt = select(table).where(table.c.id == str(key), table.c.owner == owner)
    row = db.execute(stmt.with_for_update() if lock else stmt).mappings().first()
    if not row:
        raise HTTPException(404, "记录不存在")
    return row


def slot_values(body, user, db):
    if body.ends <= body.starts or body.ends - body.starts > timedelta(days=1):
        raise HTTPException(422, "课次起止时间无效")
    if body.material_id:
        asset = db.get(Asset, str(body.material_id))
        if not asset or asset.owner != user.id:
            raise HTTPException(404, "资料不存在")
    return {
        "starts": int(body.starts.timestamp()),
        "ends": int(body.ends.timestamp()),
        "material_id": str(body.material_id) if body.material_id else None,
        "chapter": body.chapter,
        **body.model_dump(include={"teacher", "location"}, exclude_unset=True),
    }


def named(db, table, **values):
    key = db.scalar(select(table.c.id).filter_by(**values))
    if key is None:
        key = str(uuid4())
        db.execute(table.insert().values(id=key, **values))
    return key


def add_schedule(body: Schedule, user, db):
    values = slot_values(body, user, db)
    try:
        zone = ZoneInfo(body.timezone)
    except (ValueError, ZoneInfoNotFoundError):
        raise HTTPException(422, "时区无效")
    last_week = body.first_week + body.weeks - 1
    if last_week > 52:
        raise HTTPException(422, "最后一个教学周不能超过第 52 周")
    weeks = range(body.first_week, last_week + 1)
    if body.week_pattern != "all":
        parity = 1 if body.week_pattern == "odd" else 0
        weeks = [week for week in weeks if week % 2 == parity]
    if not weeks:
        raise HTTPException(422, "所选教学周范围没有符合周次规则的课次")
    term = named(db, terms, owner=user.id, name=body.term)
    course = named(db, courses, owner=user.id, term_id=term, name=body.course)
    rows = []
    for week in weeks:
        delta = timedelta(weeks=week - body.first_week)
        try:
            starts = int((body.starts.astimezone(zone) + delta).timestamp())
            ends = int((body.ends.astimezone(zone) + delta).timestamp())
        except (OverflowError, ValueError):
            raise HTTPException(422, "日期超出可排课范围")
        if ends <= starts:
            raise HTTPException(422, f"第 {week} 教学周的课次起止时间无效")
        rows.append(
            {
                **values,
                "id": str(uuid4()),
                "owner": user.id,
                "course_id": course,
                "cancelled": False,
                "teaching_week": week,
                "week_pattern": body.week_pattern,
                "starts": starts,
                "ends": ends,
            }
        )
    db.execute(lessons.insert(), rows)
    return len(rows)


@router.post("/schedule", status_code=201)
def schedule(body: Schedule, user: Principal, db: Db):
    lock_owner(db, user.id)
    try:
        count = add_schedule(body, user, db)
        db.commit()
    except IntegrityError:
        raise HTTPException(409, "同一课程在该时间已有课次")
    return {"created": count}


@router.post("/schedule/import", status_code=201)
def import_schedule(
    user: Principal,
    db: Db,
    entries: Annotated[list[tuple[int, Schedule]], Depends(csv_schedules)],
):
    lock_owner(db, user.id)
    count = 0
    for line, body in entries:
        try:
            count += add_schedule(body, user, db)
        except IntegrityError:
            raise HTTPException(409, f"第 {line} 行与已排课次重复，整份文件未导入")
        except HTTPException as exc:
            raise HTTPException(exc.status_code, f"第 {line} 行：{exc.detail}") from exc
    db.commit()
    return {"created": count}


@router.get("/lessons")
def list_lessons(user: Principal, db: Db):
    stmt = (
        select(lessons, courses.c.name.label("course"), terms.c.name.label("term"))
        .join(courses, lessons.c.course_id == courses.c.id)
        .join(terms, courses.c.term_id == terms.c.id)
        .where(lessons.c.owner == user.id)
        .order_by(lessons.c.starts)
    )
    return [dict(row) for row in db.execute(stmt).mappings()]


@router.put("/lessons/{lesson_id}")
def move(lesson_id: UUID, body: Slot, user: Principal, db: Db):
    lock_owner(db, user.id)
    row = owned(db, lessons, lesson_id, user.id, True)
    try:
        values = slot_values(body, user, db)
        if all(row[k] == v for k, v in values.items()):
            return {"id": row.id}
        invalidate(db, row.id)
        db.execute(
            update(lessons)
            .where(lessons.c.id == row.id)
            .values(revision=lessons.c.revision + 1, **values)
        )
        db.commit()
    except IntegrityError:
        raise HTTPException(409, "同一课程在该时间已有课次")
    return {"id": row.id}


@router.delete("/lessons/{lesson_id}")
def cancel(lesson_id: UUID, user: Principal, db: Db):
    lock_owner(db, user.id)
    row = owned(db, lessons, lesson_id, user.id, True)
    invalidate(db, row.id)
    db.execute(update(lessons).where(lessons.c.id == row.id).values(cancelled=True))
    db.commit()
    return {"id": row.id}


class AudioMeta(BaseModel):
    lesson_id: UUID
    size: int = Field(gt=44, le=512 * 1024 * 1024)
    sha256: str = Field(pattern="^[0-9a-f]{64}$")


@router.put("/recordings/{key}")
def begin(key: UUID, body: AudioMeta, user: Principal, db: Db):
    owned(db, lessons, body.lesson_id, user.id, True)
    values = {
        "owner": user.id,
        "lesson_id": str(body.lesson_id),
        "size": body.size,
        "sha256": body.sha256,
    }
    try:
        db.execute(
            recordings.insert().values(
                id=str(key), received=0, status="uploading", **values
            )
        )
        db.commit()
    except IntegrityError:
        db.rollback()
    row = owned(db, recordings, key, user.id)
    if any(row[k] != v for k, v in values.items()):
        raise HTTPException(409, "录音元数据冲突")
    return {"received": row.received, "status": row.status}


@router.put("/recordings/{key}/chunk")
async def append(
    key: UUID, request: Request, user: Principal, db: Db, offset: int = Query(ge=0)
):
    data = bytearray()
    async for block in request.stream():
        if len(data) + len(block) > chunk_limit:
            raise HTTPException(413, "分段上限为 1 MiB")
        data.extend(block)
    row = owned(db, recordings, key, user.id, True)
    end = offset + len(data)
    if row.status != "uploading" or row.received != offset:
        raise HTTPException(409, "请重新获取上传位置")
    if not data or end > row.size:
        raise HTTPException(422, "分段长度无效")
    path = audio / str(key)
    with path.open("r+b" if path.exists() else "w+b") as out:
        out.seek(offset)
        out.write(data)
        out.truncate()
        out.flush()
        os.fsync(out.fileno())
    status = "uploading"
    if end == row.size:
        with path.open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != row.sha256:
                db.execute(
                    update(recordings)
                    .where(recordings.c.id == str(key))
                    .values(received=0)
                )
                db.commit()
                raise HTTPException(422, "校验失败，请重新上传")
        status = "saved"
    db.execute(
        update(recordings)
        .where(recordings.c.id == str(key))
        .values(received=end, status=status)
    )
    db.commit()
    return {"received": end, "status": status}


@router.get("/recordings")
def summaries(user: Principal, db: Db):
    return [
        dict(row)
        for row in db.execute(
            select(recordings).where(recordings.c.owner == user.id)
        ).mappings()
    ]


@router.get("/recordings/{key}/audio")
def playback(key: UUID, user: Principal, db: Db):
    row = owned(db, recordings, key, user.id)
    if row.received != row.size:
        raise HTTPException(409, "录音上传中")
    return FileResponse(audio / str(key), media_type="audio/wav")


@router.post("/recordings/{key}/process")
def process(key: UUID, user: Principal, db: Db):
    row = owned(db, recordings, key, user.id, True)
    if row.status not in ("saved", "failed"):
        raise HTTPException(409, "当前状态无法提交处理")
    db.execute(
        update(recordings)
        .where(recordings.c.id == row.id)
        .values(status="queued", error=None)
    )
    db.commit()
    return {"status": "queued"}


@router.put("/recordings/{key}/questions/{segment}")
def mark_question(key: UUID, segment: int, user: Principal, db: Db):
    row = owned(db, recordings, key, user.id, True)
    if not 0 <= segment < len(row.segments or []):
        raise HTTPException(422, "转写片段不存在")
    key = named(
        db,
        personal_evidence,
        owner=user.id,
        recording_id=row.id,
        segment=segment,
        kind="student_question",
    )
    db.commit()
    return {"id": key}


@router.get("/questions")
def questions(user: Principal, db: Db):
    return [
        dict(row)
        for row in db.execute(
            select(personal_evidence).where(personal_evidence.c.owner == user.id)
        ).mappings()
    ]
