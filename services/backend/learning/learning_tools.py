"""Read-only classroom context for the runtime bound to the presented ticket."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import select

from .advice_schema import schedule as lessons
from .auth import Db, digest
from .classroom_schema import courses, personal_evidence, recordings, terms
from .db import Binding

router = APIRouter(prefix="/internal/runtime")


def runtime_owner(request, db):
    scheme, _, ticket = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not ticket:
        raise HTTPException(401)
    owner = db.scalar(
        select(Binding.owner).where(Binding.tool_digest == digest(ticket))
    )
    if owner is None:
        raise HTTPException(403)
    return owner


def lesson_query(owner):
    return (
        select(lessons, courses.c.name.label("course"), terms.c.name.label("term"))
        .join(courses, lessons.c.course_id == courses.c.id)
        .join(terms, courses.c.term_id == terms.c.id)
        .where(lessons.c.owner == owner)
    )


def describe(row):
    return {
        "lesson_id": row.id,
        "course": row.course,
        "term": row.term,
        "teacher": row.teacher,
        "location": row.location,
        "teaching_week": row.teaching_week,
        "week_pattern": row.week_pattern,
        "starts_at": datetime.fromtimestamp(row.starts, UTC).isoformat(),
        "ends_at": datetime.fromtimestamp(row.ends, UTC).isoformat(),
    }


@router.get("/lessons")
def recent(
    request: Request,
    db: Db,
    course: str = Query("", max_length=120),
    upcoming: bool = False,
    offset: int = Query(0, ge=0),
):
    owner = runtime_owner(request, db)
    now = int(datetime.now(UTC).timestamp())
    query = lesson_query(owner).where(~lessons.c.cancelled)
    if course:
        query = query.where(courses.c.name.contains(course, autoescape=True))
    if upcoming:
        query = query.where(lessons.c.starts > now).order_by(
            lessons.c.starts, lessons.c.id
        )
    else:
        query = query.where(lessons.c.starts <= now).order_by(
            lessons.c.starts.desc(), lessons.c.id
        )
    rows = db.execute(query.offset(offset).limit(11)).mappings().all()
    info = [describe(row) for row in rows[:10]]
    statuses = {item["lesson_id"]: [] for item in info}
    for lesson_id, status in db.execute(
        select(recordings.c.lesson_id, recordings.c.status)
        .where(recordings.c.owner == owner, recordings.c.lesson_id.in_(statuses))
        .order_by(recordings.c.id)
    ):
        statuses[lesson_id].append(status)
    for item in info:
        item["recordings"] = statuses[item["lesson_id"]]
    return {
        "subject": owner,
        "lessons": info,
        "next_offset": offset + 10 if len(rows) > 10 else None,
    }


@router.get("/lesson")
def detail(
    request: Request,
    db: Db,
    lesson_id: UUID,
    offset: int = Query(0, ge=0),
    recording_id: UUID | None = None,
):
    owner = runtime_owner(request, db)
    row = (
        db.execute(lesson_query(owner).where(lessons.c.id == str(lesson_id)))
        .mappings()
        .first()
    )
    if not row:
        raise HTTPException(404, "课次不存在")
    scope = (recordings.c.owner == owner, recordings.c.lesson_id == row.id)
    if not recording_id:
        summaries = db.execute(
            select(recordings.c.id, recordings.c.status)
            .where(*scope)
            .order_by(recordings.c.id)
        ).all()
        if len(summaries) > 1:
            return {
                "subject": owner,
                **describe(row),
                "select_recording": True,
                "recordings": [
                    {"recording_id": r.id, "status": r.status} for r in summaries
                ],
            }
    query = select(recordings).where(*scope)
    if recording_id:
        query = query.where(recordings.c.id == str(recording_id))
    result = []
    for recording in db.execute(query.order_by(recordings.c.id)).mappings():
        segments = recording.segments or []
        chunk = segments[offset : offset + 20]
        refs = []
        marks = set(
            db.scalars(
                select(personal_evidence.c.segment).where(
                    personal_evidence.c.owner == owner,
                    personal_evidence.c.recording_id == recording.id,
                )
            )
        )
        for i, segment in enumerate(chunk, offset):
            refs.append(
                {
                    "segment": i,
                    "start_ms": segment["start_ms"],
                    "end_ms": segment["end_ms"],
                    "quote": segment["text"][:1500],
                    "student_question": i in marks,
                }
            )
        evidence = [
            e
            for e in recording.evidence or []
            if offset <= e["segment"] < offset + len(chunk)
        ]
        result.append(
            {
                "recording_id": recording.id,
                "status": recording.status,
                "segments": refs,
                "teaching_evidence": evidence,
                "next_offset": offset + 20 if offset + 20 < len(segments) else None,
            }
        )
    return {"subject": owner, **describe(row), "recordings": result}


@router.get("/questions")
def questions(request: Request, db: Db, offset: int = Query(0, ge=0)):
    owner = runtime_owner(request, db)
    rows = (
        db.execute(
            select(
                personal_evidence.c.segment,
                recordings.c.id.label("recording_id"),
                recordings.c.segments,
                lessons.c.id.label("lesson_id"),
                courses.c.name.label("course"),
            )
            .select_from(personal_evidence)
            .join(recordings, recordings.c.id == personal_evidence.c.recording_id)
            .join(lessons, lessons.c.id == recordings.c.lesson_id)
            .join(courses, courses.c.id == lessons.c.course_id)
            .where(personal_evidence.c.owner == owner, recordings.c.owner == owner)
            .order_by(lessons.c.starts.desc(), personal_evidence.c.id)
            .offset(offset)
            .limit(21)
        )
        .mappings()
        .all()
    )
    items = []
    for r in rows[:20]:
        if 0 <= r.segment < len(r.segments or []):
            s = r.segments[r.segment]
            items.append(
                {
                    "course": r.course,
                    "lesson_id": r.lesson_id,
                    "recording_id": r.recording_id,
                    "segment": r.segment,
                    "start_ms": s["start_ms"],
                    "quote": s["text"][:1500],
                }
            )
    return {
        "subject": owner,
        "questions": items,
        "next_offset": offset + 20 if len(rows) > 20 else None,
    }
