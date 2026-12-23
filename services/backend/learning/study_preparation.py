"""Prepare at most one actionable step from each live source, without model calls."""
import re
from datetime import datetime, timedelta

from sqlalchemy import func, select

from .advice_schema import schedule
from .agent_schema import conversations, readable_payload, runs
from .classroom_schema import lessons, personal_evidence, recordings
from .db import Asset
from .library_schema import documents, pages
from .study_preview import preview_pack
from .study_progress import DAY
from .workspace_schema import notes

PAGE = re.compile(r"(?:第\s*([1-9]\d{0,4})\s*页|(?:课件|页码)\s*[·:：]\s*([1-9]\d{0,4})\s*(?:页|$))")


def reading(db, owner, data, now, catalog):
    state = data.get("reading_state") or {}
    when = data.get("reading_changed_at", 0)
    if not when or when > now or now - when > 5 * DAY:
        return None
    ref = state.get("source") or {}
    if ref.get("note_id"):
        row = db.execute(select(notes.c.id, notes.c.source["course_id"].as_string().label("cid")).where(
            notes.c.owner == owner, notes.c.id == ref["note_id"])).first()
        if not row or (row.cid and row.cid not in catalog):
            return None
        return dict(course_id=row.cid, source={"note_id": row.id},
                    title="接着看上次的笔记", reason="上次的笔记还在，可以从原文继续。", when=when)
    if not ref.get("asset_id"):
        return None
    asset = db.scalar(select(Asset).where(Asset.owner == owner, Asset.id == ref["asset_id"],
                                          ~Asset.internal_snapshot))
    if not asset or (asset.course_id and asset.course_id not in catalog):
        return None
    if ref.get("course_id") and ref["course_id"] != asset.course_id:
        return None
    page = ref.get("page", 1)
    src = dict(asset_id=asset.id, page=page, name=asset.name)
    return dict(course_id=asset.course_id, source=src, title=f"接着读第 {page} 页",
                reason=f"上次停在《{asset.name}》第 {page} 页。", when=when)


def page_pack(db, owner, src):
    if not src or "asset_id" not in src:
        return None
    from .library_index import REVISION
    text = db.scalar(select(func.left(pages.c.body, 1500)).select_from(
        pages.join(documents, documents.c.asset_id == pages.c.asset_id)
        .join(Asset, Asset.id == documents.c.asset_id)
    ).where(Asset.owner == owner, ~Asset.internal_snapshot, documents.c.revision == REVISION,
        documents.c.state.in_(("ready", "partial")), pages.c.asset_id == src["asset_id"],
        pages.c.page == src["page"]))
    return preview_pack(text)


def upcoming(db, owner, now, catalog, zone, recent, add):
    s = schedule.c
    rows = db.execute(select(schedule).where(s.owner == owner, ~s.cancelled,
        s.starts.between(now - 10 * 60, now + 18 * 3600), s.ends > now
    ).order_by(s.starts).limit(14)).mappings().all()
    if not rows:
        return
    ids = {r.material_id for r in rows if r.material_id}
    linked, extra = {}, {}
    for asset in db.scalars(select(Asset).where(Asset.owner == owner, ~Asset.internal_snapshot,
            (Asset.id.in_(ids) | Asset.lesson_id.in_([r.id for r in rows])))):
        linked[asset.id] = asset
        if asset.lesson_id:
            extra.setdefault(asset.lesson_id, []).append(asset)
    today = datetime.fromtimestamp(now, zone).date()
    seen = set()
    for row in rows:
        cid = row.course_id
        if cid in seen or cid not in catalog:
            continue
        seen.add(cid)
        asset = linked.get(row.material_id)
        if not asset and not row.material_id and len(extra.get(row.id, [])) == 1:
            asset = extra[row.id][0]
        if asset and asset.course_id and asset.course_id != cid:
            continue
        last = recent["source"] if recent and recent["course_id"] == cid else {}
        if asset:
            match = PAGE.search(row.chapter or "")
            resume = last.get("asset_id") == asset.id and not match
            page = int(match[1] or match[2]) if match else last["page"] if resume else 1
            src = dict(asset_id=asset.id, name=asset.name, page=page)
            detail = ("这节课的资料，上次读到" if resume else "课次标注" if match else "这节课的资料，从") + f"第 {page} 页" + ("开始" if not match and not resume else "")
        elif not row.material_id and last.get("asset_id"):
            src = last
            detail = f"同一门课，上次读到第 {src['page']} 页"
        else:
            # Nothing the user can actually open. Never guess from alphabetical order.
            continue
        start = datetime.fromtimestamp(row.starts, zone)
        date = "今天" if start.date() == today else "明天" if start.date() == today + timedelta(days=1) else ""
        info = " · ".join(filter(None, (date + start.strftime(" %H:%M"), row.location, row.teacher)))
        before = row.starts - now
        add("preview", (row.id, row.revision, src["asset_id"], src["page"]), cid, "打开这节课的资料"
            if asset else "课前接着读", f"{info}。{detail}。", 1, "打开课件", source=src,
            priority=100 if before <= 45 * 60 else 71 if before <= 2 * 3600 else 38,
            expires=min(row.ends, row.starts + 600), after=row.starts - 3 * 3600,
            sort=-row.starts, legacy=row.id, location=src["name"])


def questions(db, owner, now, catalog, add):
    e, r, l = personal_evidence.c, recordings.c, lessons.c
    rows = db.execute(select(e.id, e.segment, r.id.label("recording_id"),
        r.segments[e.segment].label("fragment"), l.course_id, l.ends).select_from(
            personal_evidence.join(recordings, r.id == e.recording_id).join(lessons, l.id == r.lesson_id)
        ).where(e.owner == owner, r.owner == owner, l.owner == owner, ~l.cancelled,
                e.kind == "student_question", l.ends.between(now - 7 * DAY, now)
        ).order_by(l.ends.desc(), e.segment).limit(8)).mappings()
    for row in rows:
        seg = row.fragment or {}
        if row.segment < 0 or not seg.get("text") or "start_ms" not in seg:
            continue
        offset = int(seg["start_ms"]) // 1000
        add("doubt", (row.id, row.recording_id, row.segment), row.course_id, "回听课堂上标过的疑问",
            f"你在录音 {offset // 60:02d}:{offset % 60:02d} 处标过疑问，已经定位到那一句。", 1, "回到录音",
            source=dict(recording_id=row.recording_id, segment=row.segment, start_ms=seg["start_ms"]),
            priority=57, expires=row.ends + 7 * DAY, after=row.ends + 300, sort=row.ends, legacy=row.id)
    # Only a question with an explicit course link. Do not surface private chat text
    # on the home screen, or treat asking a question as evidence of failure.
    turns = db.execute(select(runs.c.id, func.left(runs.c.text, 500).label("question"),
        readable_payload()["source"].label("source"), runs.c.created).join(conversations,
        conversations.c.id == runs.c.conversation_id).where(runs.c.owner == owner,
        conversations.c.owner == owner, ~conversations.c.archived, runs.c.capability == "chat",
        runs.c.state == "completed", readable_payload()["source"]["course_id"].as_string().is_not(None),
        readable_payload()["assessment_rule"].as_string().is_(None), readable_payload()["study_action"].as_string().is_(None),
        runs.c.created.between((now - 5 * DAY) * 1000, (now - 12 * 3600) * 1000))
        .order_by(runs.c.created.desc()).limit(12)).mappings()
    for row in turns:
        cid = row.source.get("course_id")
        if cid not in catalog or not re.search(r"[？?]|怎么|为什么|没听懂|看不懂", row.question):
            continue
        if any(row.source.get(k) for k in ("recording_id", "asset_id", "note_id")):
            continue
        when = row.created // 1000
        add("chat", row.id, cid, "回看之前提过的问题", "你聊过这门课，可以用一分钟试着自己回答。",
            1, "看看原问题", priority=22, expires=when + 5 * DAY, after=when + DAY, sort=when,
            legacy=row.id, prompt="我想复习这个问题，请先给我一个思路。" + row.question)
        break
