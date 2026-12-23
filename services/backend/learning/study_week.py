"""On-demand study history. Rebuild from live facts on every open and correction."""
import time
from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select

from . import study
from .advice_policy import settings
from .agent_schema import conversations, runs
from .auth import Db, Principal
from .study_progress import DAY, LABELS, course_map, progress, restricted, weekly
from .workspace_schema import activities

router = APIRouter(prefix="/api/agent/study-week")


def context(payload):
    scope = dict(payload.get("source") or {})
    if payload.get("note_id"):
        scope["note_id"] = payload["note_id"]
    cid = scope.get("course_id") or (payload.get("study_action") or {}).get("course") or payload.get("course_hint")
    return scope, cid


def snapshot(db, owner, anchor, now):
    if restricted(db, owner, now):
        raise HTTPException(409, "考核结束后再回看练习。")
    scope, cid = {}, None
    if anchor is not None:
        payload = db.scalar(select(runs.c.payload).join(conversations,
            conversations.c.id == runs.c.conversation_id).where(
                runs.c.owner == owner, runs.c.id == str(anchor), runs.c.state == "completed",
                conversations.c.owner == owner, ~conversations.c.archived))
        if (not payload or (payload.get("study_action") or {}).get("op") != "week"
                or payload.get("assessment_rule")):
            raise HTTPException(404, "没有找到对应的回顾记录。")
        scope, cid = context(payload)
    tz = settings(db, owner).timezone
    catalog = course_map(db, owner, now, tz)
    from .study_progress import enrich_week
    facts = progress(db, owner, now, catalog, course=cid, scope=scope)
    enrich_week(db, owner, facts, now, cid, scope)
    rows = []
    latest = {x["group"]: x for x in facts["latest"]}
    for kind, entries in (("quiz", facts["history"]), ("draft", facts["drafts"]), ("cards", facts["cards"])):
        for fact in entries:
            stamp = fact.get("at", fact["touched"]) // 1000
            if stamp < now - 7 * DAY:
                continue
            flag = fact.get("flag", "clear")
            changed = False
            if kind == "quiz":
                current = latest[fact["group"]]
                changed = (current["at"] > fact["at"] and current["correct"] and current["flag"] == "clear"
                           and (not fact["correct"] or flag in ("guess", "hint")) and flag != "disputed")
                status = "选对" if fact["correct"] else "选错"
                if flag == "disputed":
                    status = "题目存疑，已排除"
                elif flag in LABELS:
                    status += " · " + LABELS[flag]
            elif kind == "cards":
                status = f"已翻 {fact['total'] - fact['left']} / {fact['total']} 张"
                if fact["again"]:
                    status += f" · {fact['again']} 张再看"
            else:
                status = "草稿未交"
            course = catalog.get(fact["course_id"]) or {}
            rows.append(dict(id=fact["id"], kind=kind, flag=flag, status=status, changed=changed, at=stamp,
                date=datetime.fromtimestamp(stamp, ZoneInfo(tz)).strftime("%m/%d %H:%M"),
                course=course.get("course"), term=course.get("term"), location=fact["location"]))
    rows.sort(key=lambda r: r["at"], reverse=True)
    return weekly(facts, now, catalog), rows


@router.get("")
def week(user: Principal, db: Db, anchor: UUID | None = None):
    summary, rows = snapshot(db, user.id, anchor, int(time.time()))
    if rows:
        a = activities.c
        titles = dict(db.execute(select(a.id, func.left(a.product["question"].as_string(), 115))
            .where(a.owner == user.id, a.id.in_([r["id"] for r in rows if r["kind"] != "cards"]))).all())
        for row in rows:
            title = titles.get(row["id"]) or ("记忆卡" if row["kind"] == "cards" else "单选练习")
            row["title"] = " ".join(title.split())[:100] + ("…" if len(title) > 100 else "")
    return {"summary": summary, "records": rows}


@router.get("/{key}")
def open_week(key: UUID, user: Principal, db: Db, anchor: UUID | None = None):
    _, rows = snapshot(db, user.id, anchor, int(time.time()))
    if not any(row["id"] == str(key) for row in rows):
        raise HTTPException(409, "这份练习已超出回顾范围，或原资料有更新。")
    item = study.live(db, study.owned(db, user.id, key))
    if item["source"].get("unavailable") or item["source"].get("changed"):
        raise HTTPException(409, "这份练习的原资料已经变动。")
    return item
