"""Resume a request tied to a course file without asking for the goal again."""
import asyncio
import re
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select

from .advice_policy import settings
from .agent_schema import conversations, messages, runs
from .db import Asset, sessions
from .library_index import PENDING, REVISION, VISIBLE
from .library_schema import documents, pages, scans
from .study_guide import end_time, local
from .study_progress import course_map
from .study_tools import inventory


def requires_file(text):
    return bool(re.search(r"课件|讲义|教材|课本|资料库|文档|文件|幻灯片|PPT|PDF", text, re.I))


def state(db, owner, req):
    """Search misses and still-indexing documents are different from an empty course."""
    cid, target = req["course_id"], req.get("target_asset")
    if not target:
        total = inventory(db, owner, cid)
        if total["readable"]:
            return "ready"
        if total.get("indexing") or total.get("scanning"):
            return "pending"
        return "unreadable" if total["files"] else "empty"
    d = documents.c
    found = db.execute(select(Asset.id, d.revision, d.state,
        select(pages.c.page).where(pages.c.asset_id == Asset.id).exists().label("has_text"))
        .outerjoin(documents, d.asset_id == Asset.id).where(Asset.owner == owner,
            ~Asset.internal_snapshot, Asset.course_id == cid, Asset.id == target)).first()
    if not found:
        return "missing"
    if found.revision != REVISION or found.state in PENDING:
        return "pending"
    if found.state in VISIBLE and found.has_text:
        return "ready"
    if db.scalar(select(scans.c.pending).where(scans.c.asset_id == target)):
        return "pending"
    return "unreadable"


async def check_upload(run, lease, timeout=24):
    """No transaction stays open while the independent library worker reads a file."""
    from . import agent_store as store
    req = run["payload"]["guide_request"]
    if not req.get("file_required"):
        return "ready"
    clock = asyncio.get_running_loop().time
    until = clock() + timeout
    waiting = False
    while True:
        with sessions() as db:
            status = state(db, run["owner"], req)
        if status != "pending" or clock() >= until:
            return status
        if not waiting:
            store.persist(run["id"], lease, "status", {"phase": "reading_study"})
            waiting = True
        await asyncio.sleep(.6)
        if any(c["kind"] == "cancel" for c in store.pending_commands(run["id"])):
            return "cancelled"


def missing(db, row, req, now, skipped):
    """Recheck at publish time. Never describe the whole library from a search miss."""
    cid = req["course_id"]
    zone = settings(db, row.owner).timezone
    details = course_map(db, row.owner, now, zone).get(cid)
    if not details:
        return "这门课已变更，请从当前课程继续。", {}
    name = details["course"]
    expires = req.get("expires") or end_time(row.text, row.created // 1000, zone)
    if expires <= now:
        return "原来的复习时间已过。请告诉我新的学习目标。", {}
    status = state(db, row.owner, req)
    if status == "ready" and not skipped and not req.get("target_asset"):
        return None
    if status == "ready":
        message = ("课件刚刚读好了，可以继续复习。" if skipped else
                   "已收到课件，这次还没选出有原文依据的内容。可以再找一次，或换一份课件。")
    elif status == "pending":
        info = inventory(db, row.owner, cid)
        message = (f"还有 {info['pages_left']} 页在做文字识别，稍后点继续即可，不用重新上传。" if info.get("scanning")
                   else "课件还在读取中，稍后点继续即可，不用重复上传。")
    elif status == "missing":
        message = "刚才的文件已不在这门课里。可以重新选择课件。"
    elif status == "unreadable":
        message = ("这份文件还没有可读正文。" if req.get("target_asset") else "这门课的文件还没有可读正文。")
        message += "可以换一份能复制文字的课件。"
    else:
        message = "还没有课件。上传后，我会按刚才的要求带你复习。"
    prompt = dict(anchor=row.id, course_id=cid, course=name, status=status, expires=expires)
    return f"《{name}》{message}", dict(guide_material=prompt)


def resume(db, owner, conversation, anchor, hint, now, selected_course):
    """A visible, unconsumed request in this chat is the only valid continuation."""
    row = db.execute(select(runs, messages.c.data.label("reply")).select_from(
        runs.join(messages, messages.c.run_id == runs.c.id)
            .join(conversations, conversations.c.id == runs.c.conversation_id))
        .where(runs.c.owner == owner, runs.c.id == anchor, runs.c.conversation_id == str(conversation),
               conversations.c.owner == owner, ~conversations.c.archived, runs.c.state == "completed",
               messages.c.role == "assistant", messages.c.conversation_id == str(conversation),
               messages.c.data["guide_material"]["anchor"].as_string() == anchor)).mappings().first()
    if not row:
        return local("stale", anchor)
    prompt = row.reply["guide_material"]
    req = dict(row.payload.get("guide_request") or {})
    cid = req.get("course_id")
    if (not cid or not req.get("file_required") or not req.get("source_only")
            or (selected_course and selected_course != cid)
            or prompt["expires"] <= now or cid not in course_map(db, owner, now, settings(db, owner).timezone)):
        return local("stale", anchor)
    req.setdefault("original", row.id)
    req["expires"] = prompt["expires"]
    if hint.get("guide_asset") is not None:
        try:
            target = str(UUID(str(hint["guide_asset"])))
        except ValueError as exc:
            raise HTTPException(422, "请选择刚上传的课件") from exc
        if not db.scalar(select(Asset.id).where(Asset.owner == owner, ~Asset.internal_snapshot,
                         Asset.course_id == cid, Asset.id == target)):
            raise HTTPException(409, "课件已变更，请重新选择这门课的文件")
        req["target_asset"] = target
    elif prompt["status"] in ("unreadable", "missing"):
        req.pop("target_asset", None)
    return dict(retry_parent=anchor, guide_request=req)
