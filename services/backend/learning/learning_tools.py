"""Read-only classroom context for the runtime bound to the presented ticket."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import select
import httpx
from pydantic import BaseModel, ConfigDict, Field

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


class RuntimeSession(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: str = Field(min_length=1, max_length=240)
    session_id: str = Field(min_length=1, max_length=240)
    agent_id: str = Field(default="default", min_length=1, max_length=240)
    channel: str = Field(default="", max_length=100)
    write: bool = False


def runtime_conversation_ref(db, owner, body):
    from .agent_schema import conversations, native_sessions
    from .agent_native import qwenpaw_cron_session
    from .agent_imports import execution_origin_allowed
    refs = db.execute(select(native_sessions).join(conversations,
        conversations.c.id == native_sessions.c.conversation_id).where(conversations.c.owner == owner,
        native_sessions.c.engine == "qwenpaw", native_sessions.c.agent_id == body.agent_id)).mappings().all()
    bound = db.get(Binding, owner)
    allowed = [ref for ref in refs if execution_origin_allowed(db, owner, ref)]
    direct = next((ref for ref in allowed if ref.session_id == body.session_id and ref.user_id == body.user_id), None)
    if direct:
        return direct
    if not body.session_id.startswith("cron:"):
        from .agent_lineage import qwenpaw_child_reference
        child = qwenpaw_child_reference(allowed, body)
        if child:
            return child
    if not body.session_id.startswith("cron:") or not bound:
        return None
    # A cron callback is authorized by the real native job, its target and an
    # already owned mapping. Merely having a cron-shaped string grants nothing.
    for origin in dict.fromkeys([bound.qwenpaw] + [ref.origin for ref in allowed]):
        try:
            with httpx.Client(base_url=origin, headers={"X-Agent-Id": body.agent_id}, trust_env=False, timeout=10) as client:
                response = client.get("/api/cron/jobs");response.raise_for_status();jobs = response.json()
        except httpx.HTTPError:
            continue
        for job in jobs:
            target = (job.get("dispatch") or {}).get("target") or {}
            if target.get("user_id") != body.user_id or qwenpaw_cron_session(target.get("session_id"), job.get("id")) != body.session_id:
                continue
            ref = next((ref for ref in allowed if ref.origin == origin and ref.session_id == target.get("session_id") and ref.user_id == body.user_id), None)
            if ref:
                return ref
    return None


@router.post("/agent-session")
def authorize_agent_session(body: RuntimeSession, request: Request, db: Db):
    owner = runtime_owner(request, db)
    ref = runtime_conversation_ref(db, owner, body)
    legacy = body.user_id == owner and body.session_id == "learning-" + owner and body.agent_id == "default"
    if not legacy and not ref and (body.write or body.user_id != owner):
        raise HTTPException(403, "该原生会话未关联到此账号")
    if body.write and body.channel != "console":
        raise HTTPException(403, "学习内容修改需要已关联的交互会话")
    access = {"subject": owner, "allowed": True, "conversation_id": ref.conversation_id if ref else None}
    if ref and ref.get("course_scope"):
        access["course_scope"] = ref["course_scope"]
    return access


class ConversationRead(RuntimeSession):
    before: int | None = Field(default=None, ge=1)
    message_id: UUID | None = None
    offset: int = Field(default=0, ge=0)


@router.post("/conversation")
def current_agent_conversation(body: ConversationRead, request: Request, db: Db):
    access = authorize_agent_session(body, request, db)
    owner = access["subject"]
    from .agent_schema import messages, runs, in_course
    cid = access["conversation_id"]
    query = select(messages).where(messages.c.conversation_id == cid)
    scope = access.get("course_scope")
    if scope:
        query = query.join(runs,runs.c.id==messages.c.run_id).where(in_course(scope))
    if body.message_id:
        row = db.execute(query.where(messages.c.id == str(body.message_id))).mappings().first() if cid else None
        if row is None:
            raise HTTPException(404, "本次对话里没有这条消息")
        end = body.offset + 12000
        return {"subject": owner, "message_id": row.id, "role": row.role,
                "text": row.text[body.offset:end], "offset": body.offset,
                "next_offset": end if end < len(row.text) else None}
    if body.before is not None:
        query = query.where(messages.c.ordinal < body.before)
    rows = db.execute(query.order_by(messages.c.ordinal.desc()).limit(31)).mappings().all() if cid else []
    from .agent_files import hidden_snapshot_ids
    hidden = hidden_snapshot_ids(db, owner) if any(r.data.get("files") for r in rows) else set()
    from .agent_context import handoff_message, report_catalog
    output, budget = [], 32000
    for row in rows[:30]:
        entry = handoff_message(row, hidden)
        size = len(str(entry))
        if size > budget:
            if output:
                break
            entry = {k: entry[k] for k in ("id", "role", "text")}
            entry.update(metadata_truncated=True, text_truncated=len(row.text) > len(entry["text"]))
        output.append(entry)
        budget -= size
    cursor = rows[len(output)-1].ordinal if len(rows) > len(output) else None
    return {"subject": owner, "messages": output[::-1], "next_before": cursor,
            "reports": report_catalog(db, cid,scope) if cid else [],
            "scope": "同一会话。用 next_before 继续向前翻，用 message_id 和 offset 读取长消息。"}


class ReportRead(RuntimeSession):
    message_id: UUID
    offset: int = Field(default=0, ge=0)


@router.post("/conversation/report")
def current_report(body: ReportRead, request: Request, db: Db):
    identity = RuntimeSession(**body.model_dump(exclude={"message_id", "offset"}))
    access = authorize_agent_session(identity, request, db)
    from .agent_schema import messages, runs, in_course
    from .agent_reports import report_document
    query = select(messages).where(messages.c.id == str(body.message_id),
        messages.c.conversation_id == access["conversation_id"])
    if scope := access.get("course_scope"):
        query = query.join(runs,runs.c.id==messages.c.run_id).where(in_course(scope))
    row = db.execute(query).mappings().first()
    if not row or not any("research_report" in p for p in row.data.get("products", [])):
        raise HTTPException(404, "当前会话没有这份报告")
    document = report_document(row.text)
    text = document["markdown"]
    end = min(body.offset + 16000, len(text))
    return {"subject": access["subject"], "message_id": row.id, "title": document["title"],
        "markdown": text[body.offset:end], "offset": body.offset,
        "next_offset": end if end < len(text) else None, "total_chars": len(text)}


def lesson_query(owner):
    return (
        select(lessons, courses.c.name.label("course"), terms.c.name.label("term"))
        .join(courses, lessons.c.course_id == courses.c.id)
        .join(terms, courses.c.term_id == terms.c.id)
        .where(lessons.c.owner == owner)
    )


def previous_class_marks(db, run):
    if run["capability"] != "chat" or not any(word in run["text"] for word in
            ("上节课", "上堂课", "上一讲", "上次课", "课前回顾", "上次的疑点", "上次标", "上节实验")):
        return None
    from .followup_evidence import course_source
    scope = course_source(db, run["owner"], run["payload"].get("source"))
    if not scope:
        return None
    owner, course = run["owner"], scope["course_id"]
    previous = db.execute(select(lessons.c.id, lessons.c.chapter).where(
        lessons.c.owner == owner, lessons.c.course_id == course, ~lessons.c.cancelled,
        lessons.c.ends <= run["created"] // 1000)
        .order_by(lessons.c.ends.desc(), lessons.c.id).limit(1)).first()
    result = {"course": db.scalar(select(courses.c.name).where(courses.c.id == course, courses.c.owner == owner)),
              "previous_scheduled_class": previous.chapter if previous else None, "marked_passages": []}
    if previous:
        query = select(recordings.c.segments, personal_evidence.c.segment).select_from(
            recordings.join(personal_evidence, personal_evidence.c.recording_id == recordings.c.id)).where(
                recordings.c.owner == owner, recordings.c.lesson_id == previous.id,
                personal_evidence.c.owner == owner, personal_evidence.c.kind == "student_question"
            ).order_by(recordings.c.id, personal_evidence.c.segment).limit(6)
        for segments, index in db.execute(query):
            if 0 <= index < len(segments or []):
                result["marked_passages"].append({
                    "marked_quote": segments[index]["text"][:650], "start_ms": segments[index]["start_ms"],
                    "preceding_quote": segments[index - 1]["text"][:450] if index else ""})
    return result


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
        from .lesson_links import links
        evidence = [
            e
            for e in links(db, owner, row, recording.id, recording.evidence)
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
