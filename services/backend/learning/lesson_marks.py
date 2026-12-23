"""Stable identities for offline taps. Transcription and teaching can fail independently."""
from functools import lru_cache
import os
from pathlib import Path
import time
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert

from .advice_schema import schedule
from .assessment_scope import assessments
from .exam_schema import exams
from .auth import Db, Principal
from .classroom_schema import recordings
from .db import Asset
from .lesson_schema import marks

router = APIRouter(prefix="/api/classroom")


class Page(BaseModel):
    model_config = ConfigDict(extra="forbid")
    material_id: UUID
    file_revision: UUID
    page: int = Field(ge=1, le=6000, strict=True)


class Tap(Page):
    mark_id: UUID
    recording_id: UUID | None = None
    offset_ms: int | None = Field(default=None, ge=0, le=86400000, strict=True)

    @model_validator(mode="after")
    def paired(self):
        if (self.recording_id is None) != (self.offset_ms is None):
            raise ValueError("录音和时间点必须一起提供")
        return self


class Correction(Page):
    revision: int = Field(ge=1, strict=True)


def get_lesson(db, owner, key, *, lock=False, teaching=False):
    from .classroom import owned
    lesson = owned(db, schedule, key, owner, lock)
    if lesson.cancelled:
        raise HTTPException(409, "课次已取消")
    if teaching:
        check_teaching(db, owner, lesson.course_id)
    return lesson


def teaching_held(owner, course_id):
    """Use one restriction for old links, interactive teaching and queued jobs."""
    now = int(time.time())
    external = select(assessments.c.id).where(
        assessments.c.owner == owner,
        or_(assessments.c.ends_at.is_(None), assessments.c.ends_at > now),
        or_(course_id is None, assessments.c.course_id.is_(None), assessments.c.course_id == course_id),
    ).correlate_except(assessments).exists()
    exam = select(exams.c.id).where(
        exams.c.owner == owner, exams.c.state == "active", exams.c.ends_at > now,
    ).correlate_except(exams).exists()
    return or_(external, exam)


def check_teaching(db, owner, course_id):
    if db.scalar(select(teaching_held(owner, course_id))):
        raise HTTPException(409, "请先独立完成本场考核，交卷后再回看。")


def lesson_asset(db, owner, lesson, key, *, lock=False):
    q = select(Asset).where(Asset.id == str(key), Asset.owner == owner,
                            ~Asset.internal_snapshot).execution_options(populate_existing=True)
    asset = db.scalar(q.with_for_update() if lock else q)
    if (not asset or (asset.course_id != lesson.course_id and not
                     (asset.id == lesson.material_id and asset.course_id is None))
            or asset.lesson_id not in (None, lesson.id)):
        raise HTTPException(404, "本课资料已不可用，请重新选择")
    return asset


def still_visible(db, owner, lesson, location):
    try:
        asset = lesson_asset(db, owner, lesson, location["material_id"])
    except HTTPException:
        return False
    return (asset.id == location["file_revision"] and asset.course_id == location["course_at_capture"]
            and asset.lesson_id == location["lesson_at_capture"])


@lru_cache(maxsize=256)
def pdf_length(filename, size, modified_ns):
    from pypdf import PdfReader
    with Path(filename).open("rb") as stream:
        return len(PdfReader(stream).pages)


def position(db, owner, lesson, body):
    asset = lesson_asset(db, owner, lesson, body.material_id)
    if str(body.file_revision) != asset.id:
        raise HTTPException(409, "资料版本已变动，请重新打开")
    suffix = Path(asset.name).suffix.lower()
    total = None
    if suffix == ".pdf":
        path = Path(os.environ["FILE_ROOT"]) / asset.id
        try:
            total = pdf_length(str(path), asset.size, path.stat().st_mtime_ns)
        except Exception as exc:
            raise HTTPException(422, "无法核对原页，请重新选择资料") from exc
    elif suffix in {".txt", ".md", ".jpg", ".jpeg", ".png", ".webp", ".bmp"}:
        total = 1
    else:
        from .workspace_schema import materials
        total = db.scalar(select(materials.c.pages).where(
            materials.c.owner == owner, materials.c.asset_id == asset.id))
    if total is not None and body.page > total:
        raise HTTPException(422, "资料没有这一页")
    return dict(material_id=asset.id, page=body.page, file_revision=asset.id,
                course_at_capture=asset.course_id, lesson_at_capture=asset.lesson_id)


def save_tap(db, owner, lesson, tap, recording=None):
    if str(tap.recording_id or "") != (recording.id if recording else ""):
        raise HTTPException(422, "疑点与录音不对应")
    if recording and (recording.owner != owner or recording.lesson_id != lesson.id):
        raise HTTPException(404, "该录音不属于此课次")
    original = tap.model_dump(mode="json")
    key = str(tap.mark_id)
    query = select(marks).where(marks.c.id == key, marks.c.owner == owner)
    row = db.execute(query).mappings().first()
    if not row:
        here = position(db, owner, lesson, tap)
        db.execute(insert(marks).values(
            id=key, owner=owner, lesson_id=lesson.id, recording_id=original["recording_id"],
            offset_ms=tap.offset_ms, original=original, position=here, revision=1,
            created=time.time_ns() // 1_000_000).on_conflict_do_nothing())
        row = db.execute(query).mappings().first()
    # An upload retry after a page correction must never undo the correction.
    if not row or row.lesson_id != lesson.id or row.original != original:
        raise HTTPException(409, "同一疑点编号已有其他内容")
    return row


def window(segments, offset_ms):
    if not segments or offset_ms is None:
        return None
    def distance(i):
        s = segments[i]
        return max(s["start_ms"] - offset_ms, offset_ms - s["end_ms"], 0)
    i = min(range(len(segments)), key=distance)
    if distance(i) > 4000:
        return None  # Do not silently attribute a long silence to a different topic.
    center = segments[i]
    context = [dict(segment=n, start_ms=s["start_ms"], end_ms=s["end_ms"],
                    text=s["text"][:1500], speaker=s.get("speaker", "unknown"),
                    **({"speaker_confidence": s["speaker_confidence"]} if "speaker_confidence" in s else {}))
               for n in range(max(i - 2, 0), min(i + 3, len(segments)))
               if (s := segments[n])["end_ms"] >= center["start_ms"] - 15000
               and s["start_ms"] <= center["end_ms"] + 15000]
    return dict(segment=i, start_ms=context[0]["start_ms"], end_ms=context[-1]["end_ms"], context=context)


def project(db, owner, lesson, mark):
    from .classroom import owned
    item = dict(mark_id=mark.id, recording_id=mark.recording_id, offset_ms=mark.offset_ms,
                revision=mark.revision, lesson_id=lesson.id, audio=None)
    if still_visible(db, owner, lesson, mark.position):
        item.update({k: mark.position[k] for k in ("material_id", "page", "file_revision")})
    else:
        item["unavailable"] = True
    if mark.recording_id:
        rec = owned(db, recordings, mark.recording_id, owner)
        if rec.lesson_id == lesson.id:
            item["audio"] = window(rec.segments, mark.offset_ms)
    return item


@router.get("/lessons/{lesson_id}/marks")
def list_marks(lesson_id: UUID, user: Principal, db: Db):
    lesson = get_lesson(db, user.id, lesson_id, teaching=True)
    return [project(db, user.id, lesson, row) for row in db.execute(select(marks).where(
        marks.c.owner == user.id, marks.c.lesson_id == lesson.id
    ).order_by(marks.c.created.desc(), marks.c.id)).mappings()]


@router.put("/lessons/{lesson_id}/marks")
def add(lesson_id: UUID, body: Tap, user: Principal, db: Db):
    from .classroom import owned, apply_millisecond_marks
    lesson = get_lesson(db, user.id, lesson_id, lock=True, teaching=True)
    rec = owned(db, recordings, body.recording_id, user.id, True) if body.recording_id else None
    row = save_tap(db, user.id, lesson, body, rec)
    result = project(db, user.id, lesson, row)
    if rec and (result["audio"] or not rec.segments):
        apply_millisecond_marks(db, user.id, rec.id, rec.segments, [body.offset_ms])
    db.commit()
    return result


@router.patch("/marks/{key}")
def correct(key: UUID, body: Correction, user: Principal, db: Db):
    from .classroom import owned
    initial = owned(db, marks, key, user.id)
    lesson = get_lesson(db, user.id, initial.lesson_id, lock=True, teaching=True)
    row = owned(db, marks, key, user.id, True)
    new = position(db, user.id, lesson, body)
    if row.position != new:
        if row.revision != body.revision:
            raise HTTPException(409, "疑点已由另一端修改，请刷新")
        db.execute(marks.update().where(marks.c.id == row.id).values(position=new, revision=row.revision + 1))
        row = owned(db, marks, key, user.id)
    result = project(db, user.id, lesson, row)
    db.commit()
    return result
