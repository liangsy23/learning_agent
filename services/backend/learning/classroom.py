import hashlib
import os
from datetime import timedelta
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, StreamingResponse
from .study_storage import archived_audio, time_marks
from pydantic import BaseModel, Field
from sqlalchemy import select, update, delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.dialects.postgresql import insert

from .advice_policy import invalidate, lock_owner
from .advice_schema import schedule as lessons
from .auth import Db, Principal
from .classroom_schema import courses, personal_evidence, recordings, terms
from .db import Asset
from .lesson_marks import Tap, save_tap
from .timetable import Schedule, Slot, csv_schedules
from .school_import import SchoolSnapshot, parse_snapshot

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
        if table is personal_evidence and values.get("kind")=="student_question":
            from .continuations import marked
            marked(db,values["owner"],key,values["segment"])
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
    from .classroom_changes import card, current
    from .advice_policy import settings
    zone=settings(db,user.id).timezone
    changed=current(db,user.id)
    return [dict(row, timezone=zone, **({"change":card(changed[row.id])} if row.id in changed else {}))
            for row in db.execute(stmt).mappings()]


@router.post("/changes/{change}/undo")
def undo_change(change: UUID, user: Principal, db: Db):
    from .classroom_changes import undo
    value=undo(db,user.id,change)
    db.commit()
    return value


@router.post("/school/preview")
def preview_school(body: SchoolSnapshot, user: Principal):
    rows = parse_snapshot(body)
    return {"schedules": [r.model_dump(mode="json") for r in rows], "count": len(rows),
            "courses": sorted({r.course for r in rows}), "complete": body.complete}


@router.post("/school/import", status_code=201)
def import_school(body: SchoolSnapshot, user: Principal, db: Db):
    rows = parse_snapshot(body)
    lock_owner(db, user.id)
    existing = {(r.term, r.course, r.starts): r for r in db.execute(
        select(terms.c.name.label("term"), courses.c.name.label("course"), lessons.c.starts, lessons.c.ends, lessons.c.cancelled)
        .join(courses, courses.c.term_id == terms.c.id).join(lessons, lessons.c.course_id == courses.c.id)
        .where(lessons.c.owner == user.id)).mappings()}
    created, skipped = 0, 0
    for row in rows:
        old = existing.get((row.term, row.course, int(row.starts.timestamp())))
        if old:
            if old.ends != int(row.ends.timestamp()) or old.cancelled:
                raise HTTPException(409, f"《{row.course}》已有不同或已取消的课次，请先核对，整批未导入")
            skipped += 1
        else:
            created += add_schedule(row, user, db)
    db.commit()
    return {"created": created, "skipped": skipped}


@router.delete("/courses/{course_id}")
def delete_course(course_id: UUID, user: Principal, db: Db):
    """Detach recordings atomically before removing lessons. Never unlink the only original."""
    from .advice_schema import jobs, outbox, deliveries
    from .workspace_schema import notes
    from .followup_api import retire_course_reviews
    lock_owner(db, user.id)
    course = owned(db, courses, course_id, user.id, True)
    retire_course_reviews(db, user.id, course.id)
    ids = dict(db.execute(select(lessons.c.id, lessons.c.starts).where(
        lessons.c.course_id == course.id, lessons.c.owner == user.id).with_for_update()).all())
    recs = db.execute(select(recordings).where(recordings.c.lesson_id.in_(list(ids)),
                       recordings.c.owner == user.id).with_for_update()).mappings().all()
    for row in recs:
        if row.received != row.size:
            raise HTTPException(409, "这门课还有未完成的录音上传，请先续传，再解除课程关联。")
        archive_recording(db, row, course.name, ids[row.lesson_id])
    ids = list(ids)
    job_ids = select(jobs.c.id).where(jobs.c.lesson_id.in_(ids), jobs.c.owner == user.id)
    message_ids = select(outbox.c.id).where(outbox.c.job_id.in_(job_ids))
    db.execute(delete(deliveries).where(deliveries.c.message_id.in_(message_ids)))
    db.execute(delete(outbox).where(outbox.c.job_id.in_(job_ids)))
    db.execute(delete(jobs).where(jobs.c.lesson_id.in_(ids), jobs.c.owner == user.id))
    db.execute(update(Asset).where(Asset.owner == user.id, Asset.course_id == course.id).values(course_id=None, lesson_id=None))
    for note in db.execute(select(notes.c.id, notes.c.source).where(notes.c.owner == user.id)).mappings():
        if note.source.get("course_id") == course.id:
            source = {k: v for k, v in note.source.items()
                      if k not in {"course_id", "lesson_id", "course", "link_id"}}
            db.execute(notes.update().where(notes.c.id == note.id).values(source=source))
    db.execute(delete(lessons).where(lessons.c.id.in_(ids), lessons.c.owner == user.id))
    db.execute(delete(courses).where(courses.c.id == course.id, courses.c.owner == user.id))
    db.commit()
    return {"deleted": course.id, "lessons": len(ids), "archived": len(recs)}


def archive_recording(db, row, course, starts):
    db.execute(archived_audio.insert().values(recording_id=row.id, course=course, starts=starts))
    db.execute(recordings.update().where(recordings.c.id == row.id).values(lesson_id=None))


@router.post("/recordings/{key}/archive")
def archive(key: UUID, user: Principal, db: Db):
    lock_owner(db, user.id)
    row = owned(db, recordings, key, user.id, True)
    if row.lesson_id is not None:
        if row.received != row.size:
            raise HTTPException(409, "请先完成上传。")
        lesson = owned(db, lessons, row.lesson_id, user.id)
        course = owned(db, courses, lesson.course_id, user.id)
        archive_recording(db, row, course.name, lesson.starts)
        db.commit()
    return {"archived": str(key)}


@router.delete("/recordings/{key}")
def purge_archived(key: UUID, user: Principal, db: Db, confirm: UUID | None = None):
    from .workspace_schema import activities
    lock_owner(db, user.id)
    row = owned(db, recordings, key, user.id, True)
    if row.lesson_id is not None or confirm != key:
        raise HTTPException(409, "请先将原声归档，并单独确认永久删除。")
    db.execute(activities.update().where(activities.c.recording_id == row.id,
                                         activities.c.owner == user.id).values(recording_id=None))
    db.execute(delete(personal_evidence).where(personal_evidence.c.recording_id == row.id))
    db.execute(delete(recordings).where(recordings.c.id == row.id))
    # Keep the row lock until the blob has been moved out of the upload namespace.
    path = audio / row.id
    staged = audio / (row.id + "." + uuid4().hex + ".purge")
    if path.exists():
        path.rename(staged)
    try:
        db.commit()
    except Exception:
        if staged.exists():
            staged.rename(path)
        raise
    staged.unlink(missing_ok=True)
    release_marker(row).unlink(missing_ok=True)
    return {"deleted": row.id}


def release_marker(row):
    # Only a verified, intentional offload may be skipped by a course export.
    return audio / (row.id + ".released")


def released(row):
    marker = release_marker(row)
    try:
        return (not (audio / row.id).exists() and marker.is_file() and
                marker.read_text(encoding="ascii").strip() == row.sha256)
    except (OSError, UnicodeError):
        return False


def readable(row):
    try:
        return row.received == row.size and (audio / row.id).stat().st_size == row.size
    except OSError:
        return False


def verified(row):
    if readable(row):
        with (audio / row.id).open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() == row.sha256:
                return row.sha256
    raise HTTPException(409, "云端原声缺失或校验失败，请保留本机副本。")


@router.get("/recordings/{key}/verify")
def verify_audio(key: UUID, user: Principal, db: Db):
    row = owned(db, recordings, key, user.id, True)
    return {"sha256": verified(row), "size": row.size}


def stream_archive(files, omitted=()):
    # zipfile supports writing to a non-seekable sink. Drain between chunks so
    # an entire course never has to fit in RAM or in a second copy on disk.
    from zipfile import ZipFile

    class Sink:
        def __init__(self):
            self.pending = bytearray()

        def write(self, data):
            self.pending.extend(data)
            return len(data)

        def flush(self):
            pass

        def drain(self):
            data = bytes(self.pending)
            self.pending.clear()
            return data

    sink = Sink()
    with ZipFile(sink, "w") as out:
        for name, path in files:
            with path.open("rb") as source, out.open(name, "w", force_zip64=True) as dest:
                while block := source.read(chunk_limit):
                    dest.write(block)
                    yield sink.drain()
        if omitted:
            out.writestr("未包含的课堂原声.txt", "以下课次的云端原声已按要求移除，已有转写和标记保留。\n" + "\n".join(omitted))
    yield sink.drain()


@router.get("/courses/{key}/audio.zip")
def export_course(key: UUID, user: Principal, db: Db):
    from datetime import datetime
    course = owned(db, courses, key, user.id)
    rows = db.execute(select(recordings, lessons.c.starts).join(lessons, lessons.c.id == recordings.c.lesson_id)
                      .where(lessons.c.course_id == course.id, lessons.c.owner == user.id,
                             recordings.c.owner == user.id).order_by(lessons.c.starts)).mappings().all()
    if not rows:
        raise HTTPException(404, "这门课尚无已上传原声。")
    files, omitted = [], []
    for row in rows:
        date = datetime.fromtimestamp(row.starts, ZoneInfo("Asia/Shanghai")).strftime("%Y%m%d-%H%M")
        if released(row):
            omitted.append(date)
            continue
        verified(row)
        files.append((f"{date}-{row.id}.wav", audio / row.id))
    if not files:
        raise HTTPException(410, "这门课的云端原声已移除。可以在录音设备上查看本机副本。")
    return StreamingResponse(stream_archive(files, omitted), media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="course-{key}.zip"'})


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
    marks_ms: list[int] = Field(default_factory=list, max_length=64)
    marks: list[Tap] = Field(default_factory=list, max_length=64)


def segment_for_ms(segments: list[dict], offset_ms: int) -> int | None:
    if not segments:
        return None
    target = max(0, offset_ms)
    for idx, seg in enumerate(segments):
        if seg["start_ms"] <= target <= seg["end_ms"]:
            return idx
    return min(
        range(len(segments)),
        key=lambda idx: abs(segments[idx]["start_ms"] - target),
    )


def apply_millisecond_marks(db, owner: str, recording_id: str, segments, marks_ms: list[int]):
    for raw_ms in marks_ms[:64]:
        ms = max(0, min(int(raw_ms), 24 * 3600 * 1000))
        db.execute(insert(time_marks).values(recording_id=recording_id, offset_ms=ms).on_conflict_do_nothing())
        if segments:
            seg_idx = segment_for_ms(segments, ms)
            if seg_idx is not None:
                named(
                    db,
                    personal_evidence,
                    owner=owner,
                    recording_id=recording_id,
                    segment=seg_idx,
                    kind="student_question",
                )
        else:
            named(
                db,
                personal_evidence,
                owner=owner,
                recording_id=recording_id,
                segment=ms,
                kind="pending_ms",
            )


@router.put("/recordings/{key}")
def begin(key: UUID, body: AudioMeta, user: Principal, db: Db):
    lesson = owned(db, lessons, body.lesson_id, user.id, True)
    values = {
        "owner": user.id,
        "lesson_id": str(body.lesson_id),
        "size": body.size,
        "sha256": body.sha256,
    }
    db.execute(insert(recordings).values(
        id=str(key), received=0, status="uploading", **values
    ).on_conflict_do_nothing())
    row = owned(db, recordings, key, user.id, True)
    if any(row[k] != v for k, v in values.items()):
        raise HTTPException(409, "录音元数据冲突")
    if lesson.cancelled and body.marks:
        raise HTTPException(409, "已取消的课次不能新增疑点")
    for tap in body.marks:
        save_tap(db, user.id, lesson, tap, row)
    offsets = dict.fromkeys([*(tap.offset_ms for tap in body.marks), *body.marks_ms])
    if offsets:
        apply_millisecond_marks(db, user.id, row.id, row.segments, list(offsets))
    db.commit()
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
        status = "queued"
    db.execute(
        update(recordings)
        .where(recordings.c.id == str(key))
        .values(received=end, status=status)
    )
    db.commit()
    return {"received": end, "status": status}


@router.get("/recordings")
def summaries(user: Principal, db: Db):
    from .lesson_links import links
    rows = [
        dict(row, audio_available=readable(row), audio_released=released(row), archived=row.lesson_id is None)
        for row in db.execute(
            select(recordings, archived_audio.c.course.label("archived_course"),
                   archived_audio.c.starts.label("archived_starts"))
            .outerjoin(archived_audio, archived_audio.c.recording_id == recordings.c.id)
            .where(recordings.c.owner == user.id)
        ).mappings()
    ]
    if not rows:
        return rows
    classes = {r.id: r for r in db.execute(select(lessons).where(
        lessons.c.owner == user.id, lessons.c.id.in_({r["lesson_id"] for r in rows})
    )).mappings()}
    for row in rows:
        if row["evidence"]:
            lesson = classes.get(row["lesson_id"])
            row["evidence"] = list(links(db, user.id, lesson, row["id"], row["evidence"])) if lesson else []
    by_id = {r["id"]: r for r in rows}
    for rec_id, ms in db.execute(select(time_marks).where(time_marks.c.recording_id.in_(by_id))
                                 .order_by(time_marks.c.offset_ms)):
        by_id[rec_id].setdefault("marks_ms", []).append(ms)
    fields = {"pending_ms": "pending_marks_ms", "student_question": "question_segments"}
    for rec_id, kind, offset in db.execute(
        select(personal_evidence.c.recording_id, personal_evidence.c.kind, personal_evidence.c.segment).where(
            personal_evidence.c.owner == user.id,
            personal_evidence.c.kind.in_(fields),
            personal_evidence.c.recording_id.in_(by_id),
        ).order_by(personal_evidence.c.segment)
    ):
        by_id[rec_id].setdefault(fields[kind], []).append(offset)
    return rows


@router.get("/recordings/{key}/audio")
def playback(key: UUID, user: Principal, db: Db):
    row = owned(db, recordings, key, user.id)
    if row.received != row.size:
        raise HTTPException(409, "录音上传中")
    if released(row):
        raise HTTPException(410, "云端原声已移除，已有转写和标记保留。")
    if not readable(row):
        raise HTTPException(410, "云端仅有记录，原声文件缺失或长度异常。请查找本机副本。")
    return FileResponse(audio / str(key), media_type="audio/wav")


@router.post("/recordings/{key}/process")
def process(key: UUID, user: Principal, db: Db):
    # Use the worker's decoded value. PostgreSQL JSON null and SQL NULL must both retry ASR.
    row = owned(db, recordings, key, user.id, True)
    if row.lesson_id is None:
        raise HTTPException(409, "原声已归档，未关联课次。")
    if row.status in ("queued", "transcribed", "ready"):
        return {"status": row.status}
    if row.segments is None and released(row):
        raise HTTPException(410, "云端原声已移除，不能重新转写。")
    if row.status not in ("saved", "failed"):
        raise HTTPException(409, "当前状态无法提交处理")
    status = db.scalar(
        update(recordings)
        .where(recordings.c.id == row.id)
        .where(recordings.c.status.in_(("saved", "failed")))
        .values(
            status="queued" if row.segments is None else "transcribed",
            error=None,
        )
        .returning(recordings.c.status)
    )
    db.commit()
    return {"status": status or owned(db, recordings, key, user.id).status}


class TimeMark(BaseModel):
    offset_ms: int = Field(ge=0, le=24 * 3600 * 1000)


@router.post("/recordings/{key}/marks", status_code=201)
def mark_millisecond(key: UUID, body: TimeMark, user: Principal, db: Db):
    row = owned(db, recordings, key, user.id, True)
    apply_millisecond_marks(db, user.id, row.id, row.segments, [body.offset_ms])
    db.commit()
    resolved = segment_for_ms(row.segments or [], body.offset_ms)
    return {"recording_id": row.id, "offset_ms": body.offset_ms, "segment": resolved}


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


@router.delete("/recordings/{key}/questions/{segment}", status_code=204)
def unmark_question(key: UUID, segment: int, user: Principal, db: Db):
    row = owned(db, recordings, key, user.id, True)
    db.execute(
        personal_evidence.delete().where(
            personal_evidence.c.owner == user.id,
            personal_evidence.c.recording_id == row.id,
            personal_evidence.c.segment == segment,
            personal_evidence.c.kind == "student_question",
        )
    )
    db.commit()


@router.get("/questions")
def questions(user: Principal, db: Db):
    return [
        dict(row)
        for row in db.execute(
            select(personal_evidence).where(
                personal_evidence.c.owner == user.id,
                personal_evidence.c.kind == "student_question",
            )
        ).mappings()
    ]

@router.delete("/recordings/{key}/marks/{offset_ms}", status_code=204)
def remove_time_mark(key: UUID, offset_ms: int, user: Principal, db: Db):
    row = owned(db, recordings, key, user.id, True)
    db.execute(delete(time_marks).where(time_marks.c.recording_id == row.id,
                                        time_marks.c.offset_ms == offset_ms))
    # A manually flagged transcript sentence and a page annotation are independent.
    db.execute(delete(personal_evidence).where(personal_evidence.c.recording_id == row.id,
               personal_evidence.c.segment == offset_ms, personal_evidence.c.kind == "pending_ms"))
    db.commit()
