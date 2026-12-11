"""Quiet suggestions based on course activity. Listing them never schedules anything."""
import re
import time
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from .advice_api import _stored_settings_map, _write_settings_map
from .advice_policy import lock_owner, settings
from .agent_schema import conversations, runs
from .auth import Db, Principal
from .classroom_schema import courses, lessons, personal_evidence, recordings
from .db import Asset
from .workspace_schema import notes

router = APIRouter(prefix="/api/advice/study-suggestions")
DAY = 86_400
QUESTION = re.compile(r"[？?]|怎么|为什么|看不懂|没听懂|请解释|讲一下")


def suggested_items(db, owner, now):
    prefs = settings(db, owner)
    if prefs.rest_until > now:
        return []
    hidden = _stored_settings_map(db, owner).get("hidden_study_suggestions", {})
    items = []

    def add(kind, identity, title, reason, source, prompt=None):
        key = str(uuid5(NAMESPACE_URL, f"alan-suggestion:{owner}:{kind}:{identity}"))
        if key not in hidden:
            items.append(dict(id=key, title=title, reason=reason, source=source, prompt=prompt))

    if prefs.preview:
        upcoming = db.execute(select(lessons, courses.c.name.label("course")).join(
            courses, courses.c.id == lessons.c.course_id
        ).where(lessons.c.owner == owner, courses.c.owner == owner, ~lessons.c.cancelled,
                lessons.c.starts > now, lessons.c.starts <= now + 36 * 3600
        ).order_by(lessons.c.starts).limit(12)).mappings()
        seen = set()
        for lesson in upcoming:
            if lesson.course_id in seen:
                continue
            seen.add(lesson.course_id)
            linked = select(Asset).where(Asset.owner == owner, Asset.course_id == lesson.course_id,
                                        Asset.internal_snapshot.is_(False))
            asset = db.scalar(linked.where(Asset.id == lesson.material_id)) if lesson.material_id else None
            if not asset:
                asset = db.scalar(linked.order_by(Asset.name, Asset.id).limit(1))
            source = {"course_id": lesson.course_id, "course": lesson.course}
            if asset:
                source.update(asset_id=asset.id, name=asset.name, page=1)
            else:
                note = db.scalar(select(notes.c.id).where(
                    notes.c.owner == owner, notes.c.source["course_id"].as_string() == lesson.course_id
                ).order_by(notes.c.id).limit(1))
                if note:
                    source["note_id"] = note
                else:
                    continue
            add("preview", lesson.id, "预习 " + lesson.course,
                "快到这门课了，可以先翻一下已有资料。", source)
    if prefs.review:
        doubt_rows = db.execute(select(personal_evidence.c.id, personal_evidence.c.segment,
            recordings.c.id.label("recording_id"), recordings.c.segments, courses.c.name,
            courses.c.id.label("course_id")).select_from(personal_evidence.join(
                recordings, recordings.c.id == personal_evidence.c.recording_id).join(
                lessons, lessons.c.id == recordings.c.lesson_id).join(
                courses, courses.c.id == lessons.c.course_id)).where(
                    personal_evidence.c.owner == owner, recordings.c.owner == owner,
                    lessons.c.owner == owner, courses.c.owner == owner,
                    personal_evidence.c.kind == "student_question", lessons.c.ends >= now - 7 * DAY
                ).order_by(lessons.c.ends.desc(), personal_evidence.c.segment).limit(8)).mappings()
        for row in doubt_rows:
            if 0 <= row.segment < len(row.segments or []):
                segment = row.segments[row.segment]
                if segment.get("text"):
                    add("doubt", row.id, "回听 " + row.name + " 的疑点", segment["text"][:100],
                        dict(recording_id=row.recording_id, course_id=row.course_id, course=row.name,
                             segment=row.segment, start_ms=segment["start_ms"]))
        recent = db.execute(select(runs.c.id, runs.c.text, runs.c.payload).join(
            conversations, conversations.c.id == runs.c.conversation_id
        ).where(runs.c.owner == owner, conversations.c.owner == owner, ~conversations.c.archived,
                runs.c.capability == "chat", runs.c.state == "completed",
                runs.c.created.between((now - 7 * DAY) * 1000, (now - 12 * 3600) * 1000)
        ).order_by(runs.c.created.desc()).limit(35)).mappings()
        course_names = dict(db.execute(select(courses.c.id, courses.c.name).where(courses.c.owner == owner)).all())
        for turn in recent:
            course_id = (turn.payload.get("source") or {}).get("course_id")
            if not course_id:
                named = [key for key, name in course_names.items() if len(name) >= 3 and name in turn.text]
                course_id = named[0] if len(named) == 1 else None
            if course_id in course_names and QUESTION.search(turn.text) and not turn.payload.get("assessment_rule"):
                course = course_names[course_id]
                add("chat", turn.id, "回顾 " + course + " 的一个问题",
                    turn.text[:100], None, "我想用一两分钟复习这个问题：" + turn.text[:500])
                break
    return items[:min(3, prefs.daily_limit)]


@router.get("")
def suggestions(user: Principal, db: Db):
    return suggested_items(db, user.id, int(time.time()))


@router.delete("/{key}", status_code=204)
def dismiss(key: UUID, user: Principal, db: Db):
    now = int(time.time())
    lock_owner(db, user.id)
    prefs = _stored_settings_map(db, user.id)
    hidden = {item: until for item, until in prefs.get("hidden_study_suggestions", {}).items() if until > now}
    if str(key) in hidden:
        return
    if not any(item["id"] == str(key) for item in suggested_items(db, user.id, now)):
        raise HTTPException(404, "这条建议已经更新")
    hidden[str(key)] = now + 8 * DAY
    _write_settings_map(db, user.id, {**prefs, "hidden_study_suggestions": hidden})
    db.commit()
