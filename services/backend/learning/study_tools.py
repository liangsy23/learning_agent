"""Owner-scoped evidence for QwenPaw. A lookup cannot create learning history."""
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, func, or_, select

from .advice_policy import settings
from .agent_knowledge import search_key
from .agent_schema import conversations, course_scope, native_sessions, runs
from .auth import Db
from .course_match import names_for
from .db import Asset
from .learning_tools import RuntimeSession, authorize_agent_session
from .library_index import CJK_GAP, PENDING, REVISION, VISIBLE
from .library_schema import documents, pages, scans
from .study_progress import LABELS, course_map, progress, restricted, weekly
from .workspace_schema import activities

router = APIRouter(prefix="/internal/runtime/study")
PAGE_SIZE = 8
SHORT_ID = re.compile("[0-9a-f]{12}")
RANGE_TITLE = r"(考试范围|考核说明|复习范围|考试说明|考前|期末|答疑|重点|教学大纲|复习提纲)"


class Lookup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session: RuntimeSession
    course: str = Field("", max_length=120)
    term: str = Field("", max_length=120)
    offset: int = Field(0, ge=0, le=100000)


class MaterialQuery(Lookup):
    query: str = Field("", max_length=100)
    material: str = Field("", max_length=240)
    page: int | None = Field(None, ge=1, le=6000)
    ranked: bool = False


def access(body, request, db):
    auth = authorize_agent_session(body.session, request, db)
    owner, cid = auth["subject"], auth["conversation_id"]
    if not cid or body.session.channel != "console" or not db.scalar(select(conversations.c.id).where(
            conversations.c.id == cid, conversations.c.owner == owner, ~conversations.c.archived)):
        raise HTTPException(403, "请从阿蓝当前对话中打开")
    now = int(time.time())
    run = db.execute(select(runs.c.id, runs.c.payload, runs.c.text, runs.c.state).join(
        native_sessions, native_sessions.c.id == runs.c.native_ref).where(
        runs.c.owner == owner, runs.c.conversation_id == cid, runs.c.engine == "qwenpaw",
        native_sessions.c.session_id == body.session.session_id, native_sessions.c.user_id == body.session.user_id,
        native_sessions.c.conversation_id == cid, runs.c.dispatched, ~runs.c.cancel_requested,
        runs.c.state.in_(("running", "recovering")))).first()
    if restricted(db, owner, now) or (run and run.payload.get("assessment_rule")):
        raise HTTPException(409, "考核期间不能查阅个人学习记录")
    return owner, run, now, auth.get("course_scope")


def resolve_course(catalog, name, term="", pinned=None):
    """Give the model a choice on ambiguity. Never break ties by file order."""
    key, semester = search_key(name), search_key(term)
    rows = {k: item for k, item in catalog.items()
            if (not pinned or k == pinned) and (not semester or semester == search_key(item["term"]))}
    if key:
        exact = {k: v for k, v in rows.items() if search_key(v["course"]) == key}
        rows = exact or {k: v for k, v in rows.items() if len(key) >= 2 and (key in names_for(v["course"]) or key in search_key(v["course"]))}
    active = {k: v for k, v in rows.items() if v["current"]}
    if not semester and not pinned and active:
        rows = active
    if len(rows) == 1:
        return next(iter(rows)), None
    return None, dict(status="ambiguous" if rows else "not_found",
                      courses=[dict(course=v["course"], term=v["term"]) for v in list(rows.values())[:12]])


def scope_for(db, body, request):
    owner, run, now, native_scope = access(body, request, db)
    zone = settings(db, owner).timezone
    catalog = course_map(db, owner, now, zone)
    pinned = native_scope or (course_scope(run.payload) if run else None)
    # A page lookup can follow a file reference without repeating the course.
    # Resolve only an unambiguous reference in this student's visible library.
    if (not body.course.strip() and isinstance(body, MaterialQuery)
            and SHORT_ID.fullmatch(body.material.strip())):
        keys = db.scalars(select(Asset.course_id).where(
            Asset.owner == owner, ~Asset.internal_snapshot, Asset.course_id.is_not(None),
            by_handle(body.material.strip())).limit(2)).all()
        if len(keys) != 1 or (pinned and keys[0] != pinned):
            # A short handle must remain unambiguous even if the session has
            # a course. Never use a handle to switch away from that course.
            reason = "ambiguous_file" if len(keys)>1 else "no_match"
            return dict(subject=owner, status=reason), None, catalog, now, zone, run
        pinned = keys[0]
    cid, result = resolve_course(catalog, body.course, body.term, pinned)
    scope = dict(subject=owner)
    if result and pinned and isinstance(body,MaterialQuery) and body.material.strip():
        scope.update(status="no_match")
    elif result:
        scope.update(result)
    else:
        scope.update(course=catalog[cid]["course"], term=catalog[cid]["term"])
    return scope, cid, catalog, now, zone, run


def handle(key):
    return key.replace("-", "")[:12]


def by_handle(name):
    return Asset.id.startswith(name[:8] + "-" + name[8:])


def inventory(db, owner, cid):
    """The full course, independent of the model's pagination and search filters."""
    d = documents.c
    visible = (d.revision == REVISION) & d.state.in_(VISIBLE) & (
        select(pages.c.page).where(pages.c.asset_id == Asset.id).exists())
    remaining = func.coalesce(func.cardinality(scans.c.pending), 0)
    result = db.execute(select(
        func.count(Asset.id).label("files"),
        func.count(Asset.id).filter(visible).label("readable"),
        func.count(Asset.id).filter(d.state.in_(PENDING)).label("indexing"),
        func.count(Asset.id).filter(d.state.in_(("failed", "unbound"))).label("failed"),
        func.count(Asset.id).filter(d.state == "partial").label("partial"),
        func.count(Asset.id).filter(remaining > 0).label("scanning"),
        func.sum(remaining).label("pages_left"),
        func.sum(scans.c.recognized).label("recognized"),
    ).select_from(Asset).outerjoin(documents, d.asset_id == Asset.id)
        .outerjoin(scans, scans.c.asset_id == Asset.id)
        .where(Asset.owner == owner, Asset.course_id == cid, ~Asset.internal_snapshot)).mappings().one()
    return {k: v for k, v in result.items() if v or k in ("files", "readable")}


def material_rows(db, owner, cid, body=None, *, target=None):
    """List the actual library and excerpt only a small number of current pages."""
    p = pages.c
    d = documents.c
    page_number, start_at = (body.page, body.offset) if body else (None, 0)
    match = CJK_GAP.sub("", body.query.strip()).casefold() if body else ""
    name = body.material.strip() if body else ""
    exact = Asset.name == name
    stmt = select(Asset.id, Asset.name, d.state, d.revision).outerjoin(
        documents, d.asset_id == Asset.id
    ).where(Asset.owner == owner, Asset.course_id == cid, ~Asset.internal_snapshot)
    if target:
        stmt = stmt.where(Asset.id == target)
    if name:
        stmt = stmt.where(by_handle(name) if SHORT_ID.fullmatch(name) else exact)
    elif target:
        name = handle(target)
    if page_number is not None and not name:
        return {"status": "material_required"}
    if match:
        page_match = select(p.page).where(p.asset_id == Asset.id, p.folded.contains(match, autoescape=True))
        if page_number is not None:
            page_match = page_match.where(p.page == page_number)
        stmt = stmt.where(or_(func.lower(Asset.name).contains(match, autoescape=True),
                              (d.revision == REVISION) & d.state.in_(VISIBLE) & page_match.exists()))
    ranked = case((Asset.name.op("~")(RANGE_TITLE), 0), else_=1)
    rows = db.execute(stmt.order_by(ranked, Asset.name, Asset.id).offset(0 if name else start_at).limit(PAGE_SIZE+1)).all()
    if name and len(rows) > 1:
        return dict(status="ambiguous_file", choices=[dict(material=handle(r.id), name=r.name) for r in rows[:PAGE_SIZE]])
    entries = []
    for row in rows[:PAGE_SIZE]:
        readable = row.revision == REVISION and row.state in VISIBLE
        state = row.state if row.revision == REVISION else "unindexed"
        doc = dict(_id=row.id, material=handle(row.id), name=row.name, state=state, pages=[])
        entries.append(doc)
        if not readable:
            continue
        query = select(p.page, p.body, p.ocr).where(p.asset_id == row.id)
        if page_number is not None:
            query = query.where(p.page == page_number)
        if match and match not in row.name.casefold():
            query = query.where(p.folded.contains(match, autoescape=True))
        from .study_retrieval import excerpt
        found = db.execute(query.order_by(p.page).limit(4 if name else 2))
        doc["pages"] = [dict(page=n, **excerpt(text, match, 1700 if name else 400),
                        **({"ocr": True} if ocr else {})) for n, text, ocr in found]
        if page_number and not doc["pages"]:
            doc["page_missing"] = True
    return dict(status="ok" if rows else "no_match", files=entries,
                next_offset=start_at + PAGE_SIZE if len(rows) > PAGE_SIZE else None)


@router.post("/materials")
def materials(body: MaterialQuery, request: Request, db: Db):
    info, cid, _, _, _, run = scope_for(db, body, request)
    if cid:
        req = run.payload.get("guide_request") if run else None
        if req and req.get("page_choices"):
            return dict(subject=info["subject"], status="use_previous_pages",
                        message="只从刚才回答参考的原页中选择。请用本轮提供的 evidence。", files=[])
        target = req.get("target_asset") if req else None
        if body.ranked and body.query.strip() and not (body.material or body.page or body.offset):
            from .study_retrieval import retrieve
            docs = retrieve(db, info["subject"], cid, body.query, course_name=info["course"], target=target)
            info.update(status="ok" if docs else "no_match", files=docs, next_offset=None,
                        inventory=inventory(db, info["subject"], cid))
        else:
            info.update(material_rows(db, info["subject"], cid, body, target=target))
        if run and run.payload.get("guide_request"):
            from .study_decision import remember_pages
            if not any(doc.get("pages") for doc in info.get("files", [])):
                info["inventory"] = inventory(db, info["subject"], cid)
            remember_pages(db, info["subject"], run.id, cid, info)
            db.commit()
        for doc in info.get("files", []):
            doc.pop("_id")
    return info


def recent_questions(db, owner, facts, zone, offset=0):
    # Only the most recent attempt per exact exercise family matters for targeting.
    recent = sorted((x for x in facts["latest"] if x["flag"] != "disputed"),
                    key=lambda x: x["at"], reverse=True)
    selected = recent[offset:offset+PAGE_SIZE]
    a = activities.c
    items = db.execute(select(a.id, a.product["question"].as_string().label("question"),
        a.source["asset_id"].as_string().label("asset_id"), a.source["page"].label("page")
    ).where(a.owner == owner, a.id.in_([x["id"] for x in selected]))).all() if selected else []
    lookup = {row.id: row for row in items}
    result = []
    for x in selected:
        row = lookup.get(x["id"])
        if not row or not row.question:
            continue
        item = dict(record=handle(x["id"]), question=row.question[:350],
                    at=datetime.fromtimestamp(x["at"]/1000, ZoneInfo(zone)).isoformat(timespec="minutes"),
                    result="选对" if x["correct"] else "选错", location=x["location"],
                    pending=x["pending"], flag=LABELS.get(x["flag"]))
        if row.asset_id:
            item.update(material=handle(row.asset_id), page=row.page or 1)
        result.append(item)
    return dict(recent=result, next_offset=offset+PAGE_SIZE if len(recent)>offset+PAGE_SIZE else None)


@router.post("/history")
def history(body: Lookup, request: Request, db: Db):
    info, cid, catalog, now, zone, run = scope_for(db, body, request)
    if cid:
        scope = (run.payload.get("source") or {}) if run else {}
        facts = progress(db, info["subject"], now, catalog, course=cid, scope=scope)
        info.update(status="ok", today=datetime.fromtimestamp(now, ZoneInfo(zone)).date().isoformat(),
                    week=weekly(facts, now, catalog),
                    **recent_questions(db, info["subject"], facts, zone, body.offset))
    return info
