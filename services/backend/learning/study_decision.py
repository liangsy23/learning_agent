"""A QwenPaw study decision needs evidence from this exact turn.

Keep short-lived references, never a second copy of the lesson in the task.
The plugin has no API to send a student answer, change the calendar, or grade.
"""
import hashlib
from typing import Literal

from fastapi import Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, update

from .agent_schema import runs
from .auth import Db
from .db import Asset
from .learning_intent import enabled
from .learning_tools import RuntimeSession
from .library_index import REVISION, VISIBLE
from .library_schema import documents, pages
from .study_progress import restricted
from .study_skills import labels
from .study_tools import access, inventory, router

Skill = Literal["quiz", "contrast", "socratic", "layers", "graph", "flashcards", "review", "worked"]


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    skill: Skill
    evidence: str = Field(min_length=1, max_length=48)
    focus: str = Field(min_length=2, max_length=140)
    why: str = Field("", max_length=160)
    scope_evidence: str = Field("", max_length=48)


class Choose(Decision):
    session: RuntimeSession


def current_request(db, owner, key):
    payload = db.scalar(select(runs.c.payload).where(runs.c.id == key, runs.c.owner == owner,
        runs.c.engine == "qwenpaw", runs.c.capability == "chat", runs.c.dispatched,
        runs.c.state.in_(("running", "recovering")), ~runs.c.cancel_requested).with_for_update())
    if (not payload or payload.get("assessment_rule") or not payload.get("guide_request")
            or not enabled("STUDY_GUIDE") or not enabled("STUDY_AUTO")):
        return None
    return payload


def remember_pages(db, owner, key, cid, result):
    files = result.get("files", [])
    total = result.get("inventory")
    if not files and (not total or total["readable"]):
        return
    payload = current_request(db, owner, key)
    if not payload or payload.get("guide_step"):
        return
    entries = issue_pages(key, cid, result, payload)
    if entries:
        db.execute(update(runs).where(runs.c.id == key, runs.c.owner == owner)
                   .values(payload={**payload, "guide_pages": entries}))


def issue_pages(key, cid, result, payload):
    files, total = result.get("files", []), result.get("inventory")
    entries = dict(payload.get("guide_pages", {}))
    if total and not total["readable"] and (total.get("scanning") or total.get("indexing")):
        result.update(status="indexing", message="文件已收到，正文仍在处理。不能说没有资料，也不要替换成通用复习。")
        return entries
    if total and not total["readable"]:
        # A topic never passes for a citation. Only a complete, owner-scoped
        # inventory can grant this option, never an unsuccessful keyword search.
        result.update(status="unreadable" if total["files"] else "empty_library",
                      message="已核对该课程全部文件，当前没有可读正文。勿反复查询、勿假定考试范围。")
        req = payload["guide_request"]
        if req.get("course_id") == cid and not req.get("source_only") and enabled("STUDY_GENERAL"):
            tag = "g" + hashlib.sha256(f"{key}/{cid}/topic".encode()).hexdigest()[:10]
            entries[tag] = dict(course_id=cid, basis="general", has_files=bool(total["files"]))
            result["topic"] = dict(evidence=tag, message="本课缺少可读材料，直接用这个 evidence 选一个通用基础活动。")
        else:
            result["message"] += "此次没有通用模式授权，只问一个必要的问题。"
    # All references point to a bounded, re-readable span. A stale turn, page
    # change or course reassignment invalidates the reference.
    from .study_pages import reference
    for doc in files:
        if not doc["pages"]:
            continue
        aid = doc["_id"]
        if not aid:
            continue
        for page in doc["pages"]:
            raw = page["excerpt"]
            if not raw.strip():
                continue
            ref = reference(cid, aid, page)
            stamp = ref["digest"]
            key_text = f"{key}/{cid}/{aid}/{page['page']}/{page['start']}/{stamp}"
            tag = "p" + hashlib.sha256(key_text.encode()).hexdigest()[:10]
            page["evidence"] = tag
            entries[tag] = ref
    return dict(list(entries.items())[-48:])


def recent_sources(db, run, previous=None, *, goal="", course_name=""):
    """Refresh a continuation's evidence. Old tokens can remain in native history."""
    from .study_retrieval import retrieve
    from .study_tools import material_rows
    req = run["payload"]["guide_request"]
    cid, owner = req.get("course_id"), run["owner"]
    target = req.get("target_asset")
    if not cid:
        return None
    total = inventory(db, owner, cid)
    pinned_scope = req.get("scope_ref")
    if pinned_scope and (cid != pinned_scope["course_id"] or not read_page(db, owner, pinned_scope)):
        from fastapi import HTTPException
        raise HTTPException(409, "原来的范围通知已变更，请重新查询。")
    candidates = []
    choices = [req["answer_ref"]] if req.get("answer_ref") else req.get("page_choices")
    if choices:
        for ref in choices:
            source = read_page(db, owner, ref)
            if not source or source["course_id"] != cid:
                from .study_pages import MOVED
                from fastapi import HTTPException
                raise HTTPException(409, MOVED)
            candidates.append(dict(_id=ref["asset_id"], name=source["name"], role="topic",
                pages=[dict(page=ref["page"], start=ref["start"], excerpt=source["quote"],
                            ocr=source.get("ocr", False))]))
    elif total["readable"]:
        candidates = retrieve(db, owner, cid, goal or run.get("text", ""), course_name=course_name,
                              terms=[] if pinned_scope else None, scope_ref=pinned_scope,
                              target=target, include_scope=not previous, allow_preview=True)
    if not candidates and total["readable"] and (target or not previous):
        # A failed topic search never grants permission to invent a source.
        # Provide a small inventory so the agent can choose a better query.
        reading = material_rows(db, owner, cid, target=target)
        candidates = [dict(doc, role="preview") for doc in reading["files"] if doc["pages"]]
    last = (previous or {}).get("asset_id")
    if last and not target and not choices and previous.get("digest"):
        original = read_page(db, owner, previous)
        if original:
            # Keep the exact span, including a page beyond the preview window.
            candidates = [x for x in candidates if x["_id"] != last]
            from .study_tools import handle
            candidates.insert(0, dict(_id=last, material=handle(last), name=original["name"], role="previous",
                pages=[dict(page=original["page"], excerpt=original["quote"], start=previous["start"],
                            ocr=original.get("ocr", False))]))
    # A short preview enters the model. Only stable spans and digests are
    # written to the run, atomically with its dispatch marker.
    result = {"inventory": total, "files": candidates[:4]}
    for doc in result["files"]:
        doc["pages"] = doc["pages"][:2]
        for page in doc["pages"]:
            if doc["_id"] != last and not choices:
                page["excerpt"] = page["excerpt"][:520]
    entries = issue_pages(run["id"], cid, result, run["payload"])
    if entries:
        run["payload"]["guide_pages"] = entries
    preview = {}
    for doc in result["files"]:
        doc.pop("_id")
        if doc["pages"] and doc.get("role") in ("topic", "scope") and doc["pages"][0].get("evidence"):
            role = "scope" if doc["role"] == "scope" else "lesson"
            preview.setdefault(role, doc["pages"][0]["evidence"])
    if preview:
        run["payload"]["guide_preview"] = preview
    return result


def read_page(db, owner, ref):
    from .classroom_schema import courses
    if ref.get("basis") == "general":
        title = db.scalar(select(courses.c.name).where(courses.c.owner == owner, courses.c.id == ref["course_id"]))
        total = inventory(db, owner, ref["course_id"])
        if not title or not enabled("STUDY_GENERAL") or any(total.get(k) for k in ("readable", "scanning", "indexing")):
            return None
        return dict(course_id=ref["course_id"], course=title, basis="general", quote="")
    a, p, d = Asset, pages.c, documents.c
    row = db.execute(select(a.name, courses.c.name.label("course"), p.ocr,
        func.substr(p.body, ref["start"], ref["size"]).label("quote"))
        .select_from(a).outerjoin(courses, courses.c.id == a.course_id)
        .join(documents, d.asset_id == a.id).join(pages, p.asset_id == a.id)
        .where(a.owner == owner, ~a.internal_snapshot, (courses.c.owner == owner) | a.course_id.is_(None),
               a.id == ref["asset_id"], a.course_id == ref["course_id"], d.revision == REVISION,
               d.state.in_(VISIBLE), p.page == ref["page"])).first()
    if not row or hashlib.sha256(row.quote.encode()).hexdigest() != ref["digest"]:
        return None
    return dict(asset_id=ref["asset_id"], page=ref["page"], course_id=ref["course_id"],
                course=row.course, name=row.name, quote=row.quote, **({"ocr": True} if row.ocr else {}))


@router.post("/step")
def decide(body: Choose, request: Request, db: Db):
    owner, run, now, _ = access(body, request, db)
    return choose_step(db, owner, run.id if run else None, now, body)


def choose_step(db, owner, key, now, body: Decision):
    info = dict(subject=owner)
    payload = current_request(db, owner, key) if key else None
    if not payload or restricted(db, owner, now):
        return dict(**info, status="not_requested", message="本轮不创建新活动。按普通对话回答。")
    if payload.get("guide_step"):
        return dict(**info, status="already_chosen", skill=payload["guide_step"]["skill"])
    if not enabled("STUDY_SKILLS") or (body.skill == "quiz" and not enabled("STUDY_QUIZ")):
        return dict(**info, status="disabled", message="这项能力暂时关闭，不要声称已生成。")
    chosen = payload.get("guide_pages", {}).get(body.evidence.strip())
    guide = payload["guide_request"]
    if guide.get("answer_ref") and chosen != guide["answer_ref"]:
        return dict(**info, status="needs_reference",
                    message="当前接续的是刚才的作答。请使用本轮提供的原题出处，学习方式由你选择。")
    if guide.get("page_choices") and (chosen not in guide["page_choices"] or body.skill != guide["page_skill"]):
        return dict(**info, status="needs_reference",
                    message=f"请从上一条回答引用的原页里选择，学习方式为 {guide['page_skill']}。")
    if chosen and chosen.get("basis") == "general" and guide.get("source_only"):
        return dict(**info, status="missing_source", message="学生要求以原资料为准。")
    page = read_page(db, owner, chosen) if chosen else None
    if (not page or (guide.get("course_id") and chosen["course_id"] != guide["course_id"])
            or (guide.get("target_asset") and chosen.get("asset_id") != guide["target_asset"])):
        return dict(**info, status="missing_source",
                    message="上轮的编号已经失效，这不代表资料缺失。请使用本轮实时资料的 evidence，或重新调用 learning_course_materials 获取，再选一次。")
    from .study_retrieval import SCOPE, range_notice
    if range_notice(page["quote"]) or chosen == guide.get("scope_ref"):
        return dict(**info, status="needs_lesson",
                    message="这一段是考试范围，不能直接用来讲解或命题。用范围内的知识点再查讲义，把讲义作为 evidence，范围作为 scope_evidence。")
    if body.skill not in ("contrast", "layers") and guide["mode"] == "explain":
        return dict(**info, status="needs_explanation", message="学生希望先讲解，请改用讲解或辨析。")
    if guide["mode"] == "worked" and body.skill != "worked":
        return dict(**info, status="needs_example", message="学生想先看一道分步例题，请选择 worked。")
    if body.skill != "quiz" and guide["mode"] == "test":
        return dict(**info, status="needs_test", message="学生要求先尝试作答，请选择 quiz。")
    step = dict(skill=body.skill, focus=body.focus, source=chosen)
    if not guide.get("previous") and not guide.get("page_choices"):
        step["why"] = body.why
        support = payload.get("guide_pages", {}).get(body.scope_evidence)
        if (support and support["course_id"] == chosen["course_id"] and support != chosen and
                (notice := read_page(db, owner, support)) and SCOPE.search(notice["quote"])):
            step["support"] = support
    db.execute(update(runs).where(runs.c.id == key, runs.c.owner == owner)
               .values(payload={**payload, "guide_step": step}))
    db.commit()
    return dict(**info, status="chosen", skill=body.skill, label=labels[body.skill],
                message="本轮只执行这一项。应用会另行呈现互动内容，不要在正文重复题面、答案、解析或承诺完成。")
