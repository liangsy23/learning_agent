"""Rebuildable paths over the student's current lesson, not a model-owned reading list."""
import hashlib
import json
from pathlib import Path
import time
from typing import Literal
from uuid import UUID, NAMESPACE_URL, uuid4, uuid5

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from . import lesson_marks as taps
from .auth import Db, Principal
from .classroom import owned
from .classroom_schema import courses, recordings
from .db import Asset
from .lesson_requirements import extract_requirements, settle
from .lesson_schema import actions, marks, readings, requirements
from .library_index import ready
from .library_schema import documents, pages
from .reading_path import ROLES, assignment, heading, plan_reading, question_terms, slide_range, transitions
from .study_retrieval import book_neighborhood

router = APIRouter(prefix="/api/classroom")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Selection(Strict):
    role: Literal["slides", "primary", "supplement", "homework", "notice", "syllabus"]
    material_id: UUID
    file_revision: UUID
    # Physical page minus printed page. Null means don't guess.
    printed_offset: int | None = Field(default=None, ge=-6000, le=6000, strict=True)


class Edit(Strict):
    revision: int = Field(ge=0, strict=True)
    sources: list[Selection] = Field(max_length=10)


class Request(Strict):
    session: str | None = Field(default=None, max_length=40)


class Action(Request):
    kind: Literal["open", "confirm", "annotation", "annotate", "quiz"]
    request_id: UUID
    version: str = Field(pattern=r"^[a-f0-9]{64}$")
    link_id: UUID | None = None
    claim_id: UUID | None = None
    action: str | None = Field(default=None, max_length=40)
    annotation_version: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    content: str | None = Field(default=None, max_length=2000)


def selection(asset, role, offset=None):
    return dict(material_id=asset.id, file_revision=asset.id, role=role, printed_offset=offset,
                course_at_capture=asset.course_id, lesson_at_capture=asset.lesson_id)


def load_selection(db, owner, lesson):
    row = db.execute(select(readings).where(readings.c.owner == owner,
                     readings.c.lesson_id == lesson.id)).mappings().first()
    sources = list(row.sources) if row else []
    if lesson.material_id and not any(s["role"] == "slides" or s["material_id"] == lesson.material_id
                                      for s in sources):
        try:
            asset = taps.lesson_asset(db, owner, lesson, lesson.material_id)
        except HTTPException:
            pass
        else:
            sources.append(selection(asset, "slides"))
    docs, gaps = [], []
    for item in sources:
        if not taps.still_visible(db, owner, lesson, item):
            gaps.append(ROLES[item["role"]] + "已移走或版本变化，请重新选择。")
            continue
        asset = db.get(Asset, item["material_id"])
        docs.append(dict(item, name=asset.name))
    return dict(revision=row.revision if row else 0, sources=docs, gaps=gaps)


@router.get("/lessons/{lesson_id}/reading")
def reading(lesson_id: UUID, user: Principal, db: Db):
    lesson = taps.get_lesson(db, user.id, lesson_id)
    return load_selection(db, user.id, lesson)


@router.put("/lessons/{lesson_id}/reading")
def configure(lesson_id: UUID, body: Edit, user: Principal, db: Db):
    from .lesson_links import extend
    lesson = taps.get_lesson(db, user.id, lesson_id, lock=True, teaching=True)
    sources = []
    for item in body.sources:
        asset = taps.lesson_asset(db, user.id, lesson, item.material_id)
        if str(item.file_revision) != asset.id:
            raise HTTPException(409, "文件版本已变化")
        if any(s["material_id"] == asset.id or
               (item.role in ("slides", "primary", "homework") and item.role == s["role"]) for s in sources):
            raise HTTPException(422, "请勿重复选择同一资料或主要角色")
        sources.append(selection(asset, item.role, item.printed_offset))
    current = db.execute(select(readings).where(readings.c.owner == user.id,
                         readings.c.lesson_id == lesson.id)).mappings().first()
    if not current or sources != current.sources:
        if body.revision != (current.revision if current else 0):
            raise HTTPException(409, "另一端修改了资料选择，请刷新")
        values = dict(revision=body.revision+1, sources=sources)
        db.execute(insert(readings).values(lesson_id=lesson.id, owner=user.id, **values)
                   .on_conflict_do_update(index_elements=[readings.c.lesson_id], set_=values))
    result = load_selection(db, user.id, lesson)
    # A student may add a book after processing. Refresh only derived links on
    # explicit selection, preserving the original transcript and analysis items.
    ready_recordings = select(recordings).where(recordings.c.owner == user.id,
        recordings.c.lesson_id == lesson.id, recordings.c.status == "ready")
    for recording in db.execute(ready_recordings).mappings():
        if recording.segments and recording.evidence:
            entries = extend(db, user.id, lesson, result, recording.segments, recording.evidence)
            if entries != recording.evidence:
                db.execute(recordings.update().where(recordings.c.id == recording.id,
                    recordings.c.owner == user.id).values(evidence=entries))
    db.commit()
    return result


@router.get("/recordings/{recording_id}/links/{link_id}")
def open_recording_link(recording_id: UUID, link_id: UUID, user: Principal, db: Db):
    from .lesson_links import links
    row = owned(db, recordings, recording_id, user.id)
    lesson = taps.get_lesson(db, user.id, row.lesson_id, teaching=True)
    for entry in links(db, user.id, lesson, row.id, row.evidence):
        if entry.get("link_id") == str(link_id):
            return dict(asset_id=entry["material_id"], page=entry["page"], course_id=lesson.course_id)
    raise HTTPException(404, "课堂引用已失效，请重新定位")


def scope(db, owner, lesson, recording, docs, topic=None):
    """Recompute on an explicit request; no additional ASR or model calls."""
    course = owned(db, courses, lesson.course_id, owner)
    topic = topic or lesson.chapter
    claims = []
    evidence = []
    if recording:
        evidence.append((recording.id, digest(recording.segments)))
        for item in extract_requirements(recording.segments or [], topic):
            claims.append(dict(item, source="audio", recording_id=recording.id, file_revision=None))
    for doc in docs:
        if doc["role"] not in ("notice", "syllabus"):
            continue
        rows = [dict(text=r.body, page=r.page, speaker=doc["role"]) for r in db.execute(
            select(pages.c.page, pages.c.body).join(documents).where(ready(),
            pages.c.asset_id == doc["material_id"]).order_by(pages.c.page))]
        evidence.append((doc["material_id"], doc["role"], digest(rows)))
        for item in extract_requirements(rows, topic):
            claims.append(dict(item, source=doc["role"], material_id=doc["material_id"],
                               file_revision=doc["file_revision"], segment=None))
    version = digest([1, lesson.id, lesson.revision, lesson.chapter, course.term_id, evidence, claims])
    for i, claim in enumerate(settle(claims)):
        claim.update(claim_id=str(uuid5(NAMESPACE_URL, version + ":" + str(i))),
                     course_id=course.id, lesson_id=lesson.id, term_id=course.term_id)
    key = (requirements.c.owner == owner, requirements.c.lesson_id == lesson.id,
           requirements.c.version == version)
    db.execute(insert(requirements).values(owner=owner, lesson_id=lesson.id, version=version,
               claims=claims, confirmed={}, created=time.time_ns() // 1_000_000).on_conflict_do_nothing())
    confirmed = db.scalar(select(requirements.c.confirmed).where(*key))
    for claim in claims:
        choice = confirmed.get(claim_scope(claim))
        if choice and claim["status"] in ("unconfirmed", "active", "conflict"):
            claim["status"] = "confirmed" if claim["claim_id"] == choice else "superseded"
    return version, claims, confirmed


def claim_scope(claim):
    return digest([claim["session"], claim["topic"], claim["action"]])


def neighborhoods(db, owner, lesson, mark, docs):
    """Resolve the slide topic first. Allocate every textbook its own retrieval budget."""
    topic = lesson.chapter.strip()
    slides = next((d for d in docs if d["role"] == "slides"), None)

    def collect(doc, terms, radius, labels=()):
        anchors = [mark["page"]] if mark["material_id"] == doc["material_id"] else []
        doc["pages"], doc["ocr"] = book_neighborhood(db, owner, doc["course_at_capture"],
            doc["material_id"], [t.casefold() for t in terms if len(t) > 1], anchors=anchors, radius=radius, labels=labels)
        for n in anchors:
            doc["pages"].setdefault(n, "")  # Visible image, possibly waiting for OCR.

    if slides:
        collect(slides, [topic], 9)
        if not topic:
            topic = heading(slides["pages"].get(mark["page"], ""))
        group, terms = slide_range(slides, mark, topic)
    else:
        group, terms = [], [topic]
    before, after = transitions(slides, group, mark)
    for doc in docs:
        if doc == slides:
            continue
        if doc["role"] == "primary":
            collect(doc, [before, after, *terms], 8)
        elif doc["role"] == "homework":
            labels = question_terms(assignment(slides, group, mark))
            collect(doc, [*terms, "作业", "习题"], 2, labels)
        elif doc["role"] == "supplement":
            collect(doc, terms, 10)
        elif doc["material_id"] == mark.get("material_id"):
            collect(doc, [], 1)
    return topic


def recording_locations(db, owner, lesson, audio, segment, docs):
    from .lesson_links import by_segment
    from .reading_path import printed
    selected = {doc["material_id"]: doc for doc in docs}
    refs = []
    for item in by_segment(db, owner, lesson, audio).get(segment, []):
        if not item.get("link_id"):
            continue
        key, page = item["material_id"], item["page"]
        doc = selected.get(key, {})
        raw = doc.get("pages", {}).get(page, "")
        refs.append(dict(link_id=item["link_id"], material_id=key, file_revision=key,
                         name=doc.get("name") or db.get(Asset, key).name, page=page,
                         printed_page=printed(doc, page, raw), excerpt=item.get("material_quote", "")[:530],
                         ocr=page in doc.get("ocr", []), scan=False))
    return refs


def build(db, owner, key, session=None):
    initial = owned(db, marks, key, owner)
    lesson = taps.get_lesson(db, owner, initial.lesson_id, lock=True, teaching=True)
    mark = taps.project(db, owner, lesson, owned(db, marks, key, owner))
    if mark.get("unavailable"):
        raise HTTPException(409, "标记的资料已失效，请先校正")
    data = load_selection(db, owner, lesson)
    docs = data["sources"]
    if not any(d["material_id"] == mark["material_id"] for d in docs):
        docs.append(selection(taps.lesson_asset(db, owner, lesson, mark["material_id"]), "marked"))
        docs[-1]["name"] = db.get(Asset, mark["material_id"]).name
    audio = owned(db, recordings, mark["recording_id"], owner) if mark["recording_id"] else None
    if audio and audio.lesson_id != lesson.id:
        raise HTTPException(404, "录音已移走")
    topic = neighborhoods(db, owner, lesson, mark, docs)
    if audio and mark["audio"]:
        mark["audio"]["links"] = recording_locations(db, owner, lesson, audio, mark["audio"]["segment"], docs)
    req_version, claims, confirmed = scope(db, owner, lesson, audio, docs, topic)
    sessions = list(dict.fromkeys(r["session"] for r in claims if r["status"] not in (
        "historic", "application", "conditional", "superseded")))
    if session and session not in sessions:
        raise HTTPException(409, "场次已变动，请重新查看")
    current = session or (sessions[0] if len(sessions) == 1 else None)
    result = plan_reading(topic, mark, docs, [r for r in claims if r["session"] == current])
    if sessions and not current:
        result["gaps"].append("有多个场次，请先选本次考核。")
    result["gaps"].extend(data["gaps"])
    result.update(mark=mark, topic=topic, requirements=claims, requirement_version=req_version,
                  selection_revision=data["revision"], sessions=sessions, session=current)
    result["version"] = digest(result)
    return result, confirmed


@router.post("/marks/{key}/route")
def route(key: UUID, body: Request, user: Principal, db: Db):
    result, _ = build(db, user.id, key, body.session)
    db.commit()
    return result


def find_link(plan, key):
    for item in (plan["mark"].get("audio") or {}).get("links", []):
        if item["link_id"] == str(key):
            return item
    for step in plan["steps"]:
        for item in step["links"]:
            if item["link_id"] == str(key):
                return item
    raise HTTPException(404, "引用已失效，请重新定位")


def confirm(db, owner, plan, choices, body):
    claim = next((c for c in plan["requirements"] if c["claim_id"] == str(body.claim_id)), None)
    if not claim or claim["status"] not in ("conflict", "unconfirmed") or claim["required"] is None:
        raise HTTPException(409, "该要求不需要确认")
    db.execute(requirements.update().where(requirements.c.owner == owner,
        requirements.c.lesson_id == plan["mark"]["lesson_id"],
        requirements.c.version == plan["requirement_version"]).values(
            confirmed={**choices, claim_scope(claim): claim["claim_id"]}))
    return {"confirmed": True, "claim_id": claim["claim_id"]}


def annotation(db, owner, item, body):
    from .workspace import Annotation, annotate, read_page
    page = read_page(db, owner, item["material_id"], item["page"])
    if body.kind == "annotate":
        text = (body.content or "").strip()
        if not text or not body.annotation_version:
            raise HTTPException(422, "请先读取原批注，再填写要追加的内容")
        if page["annotation_version"] != body.annotation_version:
            # Recover a successful upstream append even if our DB transaction
            # was interrupted before the receipt became durable.
            tail = "\n" + text
            existing = page["annotation"]
            prefix = "" if existing == text else existing[:-len(tail)] if existing.endswith(tail) else None
            if prefix is None or hashlib.sha256(prefix.encode()).hexdigest() != body.annotation_version:
                raise HTTPException(409, "原页已有新批注，请重新读取")
        else:
            content = (page["annotation"] + "\n" if page["annotation"] else "") + text
            if len(content) > 8000:
                raise HTTPException(422, "追加后超出原页批注容量，请缩短内容")
            page = annotate(db, owner, Annotation(asset_id=item["material_id"], page=item["page"],
                            content=content, version=body.annotation_version), commit=False)
    return {k: page[k] for k in ("asset_id", "page", "annotation", "annotation_version")}


def quiz(db, owner, plan, item, body):
    from . import study
    from .workspace_schema import activities
    from .workspace import binding
    if not study.enabled("STUDY_QUIZ"):
        raise HTTPException(503, "当前未开放出题")
    exercise = next((p for p in plan["practice"] if p["link_id"] == item["link_id"]
                     and p["action"] == body.action), None)
    if not exercise:
        raise HTTPException(422, "当前资料与考核动作不匹配")
    lesson = taps.get_lesson(db, owner, plan["mark"]["lesson_id"], teaching=True)
    source = dict(course_id=lesson.course_id, lesson_id=lesson.id,
                  asset_id=item["material_id"], page=item["page"], file_revision=item["file_revision"],
                  mark_id=plan["mark"]["mark_id"], link_id=item["link_id"], action=exercise["action"])
    data = dict(source, excerpt=item["excerpt"], focus=exercise["label"], topic=plan["topic"])
    schema, goal = study.schemas["quiz"]
    url = binding(db, owner).qwenpaw
    product = study.run_model(url, owner, "quiz", goal + "只考本次要求的动作：" + exercise["label"], schema, data)
    product = study.verify_product("quiz", product, item["excerpt"])
    # The model can generate a question, never grant itself access to a file.
    fresh, _ = build(db, owner, plan["mark"]["mark_id"], body.session)
    if fresh["version"] != plan["version"] or binding(db, owner).qwenpaw != url:
        raise HTTPException(409, "资料或考核要求已变化，请重新查看")
    key = str(uuid4())
    db.execute(activities.insert().values(id=key, owner=owner, kind="quiz", source=source,
               product=product, created=time.time_ns() // 1_000_000))
    return {"activity_id": key, "action": exercise["action"]}


@router.post("/marks/{key}/action")
def act(key: UUID, body: Action, user: Principal, db: Db):
    owner = user.id
    plan, choices = build(db, owner, key, body.session)
    request_id = str(body.request_id)
    signature = digest([str(key), body.model_dump(mode="json")])
    prior = db.execute(select(actions).where(actions.c.owner == owner,
                       actions.c.request_id == request_id)).mappings().first()
    if prior and signature != prior.fingerprint:
        raise HTTPException(409, "该请求编号已用于其他操作")
    if body.kind == "confirm" and prior and any(
            r["claim_id"] == str(body.claim_id) and r["status"] == "confirmed" for r in plan["requirements"]):
        return prior.receipt
    if body.version != plan["version"]:
        raise HTTPException(409, "本课来源或要求已变化，请重新定位")
    if prior:
        return prior.receipt
    if body.kind == "confirm":
        result = confirm(db, owner, plan, choices, body)
    else:
        item = find_link(plan, body.link_id)
        if body.kind == "open":
            return item
        if body.kind == "quiz":
            result = quiz(db, owner, plan, item, body)
        else:
            result = annotation(db, owner, item, body)
            if body.kind == "annotation":
                db.commit()
                return result
    db.execute(actions.insert().values(lesson_id=plan["mark"]["lesson_id"], owner=owner,
               mark_id=str(key), request_id=request_id, fingerprint=signature, receipt=result))
    db.commit()
    return result


@router.get("/marks/{key}/image/{link_id}")
def image(key: UUID, link_id: UUID, version: str, user: Principal, db: Db, session: str | None = None):
    from .library_scan import preview
    plan, _ = build(db, user.id, key, session)
    item = find_link(plan, link_id)
    if version != plan["version"]:
        raise HTTPException(409, "请重新查看路线")
    if Path(item["name"]).suffix.lower() != ".pdf":
        raise HTTPException(415, "请从阅读器打开原件")
    db.commit()
    return Response(preview(item["material_id"], item["page"]), media_type="image/png")
