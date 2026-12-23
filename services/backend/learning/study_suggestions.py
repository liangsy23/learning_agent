"""Just-in-time, cross-device study continuation. GET never counts an impression."""
import time
from datetime import datetime
from typing import Literal
from uuid import NAMESPACE_URL, UUID, uuid5
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from . import study
from .advice_api import _stored_settings_map, _write_settings_map
from .advice_policy import Settings, lock_owner, quiet_until, recent_opportunities
from .agent_schema import conversations, messages, runs
from .auth import Db, Principal
from .classroom_schema import courses
from .study_preparation import page_pack, questions, reading, upcoming
from .study_progress import DAY, course_map, progress, restricted
from .workspace_schema import activities, appearances

router = APIRouter(prefix="/api")
RETRY_DELAY = 4 * 3600
COOLDOWN = 12 * 3600
UNAVAILABLE = "这条建议的依据已经变了，请重新看一下。"


def exercise_steps(facts, add):
    for x in facts["drafts"]:
        when = x["touched"] // 1000
        detail = ("选好的答案和写下的思路都在" if x["selected"] else "写下的思路还在") if x["written"] else "选好的答案还在"
        add("draft", (x["id"], x["revision"]), x["course_id"], "接着做上次那道题",
            f"还没提交，{detail}。", 2, "继续作答", priority=85, location=x["location"],
            after=when + 600, expires=when + 4 * DAY, sort=when, activity=x["id"])
    for x in facts["latest"]:
        flag = x["flag"]
        if x["pending"] or flag == "disputed" or (flag == "clear" and x["correct"]):
            continue
        why = {"guess": "你标记了“这次是蒙的”", "hint": "你标记了“看过提示”"}.get(flag)
        if why:
            reason = why + "。这次先不看解析，试着独立做一次。"
        else:
            reason = "这道题上次选错了。再试一次，原答和当时的理由都会保留。"
        when = x["at"] // 1000
        add("retry", (x["id"], x["revision"]), x["course_id"], "不看答案，再试一次",
            reason, 2, "重做原题", priority=68 if why else 64, after=when + RETRY_DELAY,
            expires=when + 14 * DAY, sort=when, activity=x["id"], location=x["location"])
    for x in facts["cards"]:
        if not x["again"] and not x["left"]:
            continue
        when = x["touched"] // 1000
        reason = (f"上次有 {x['again']} 张你标了再看，先从这一组开始。" if x["again"]
                  else f"这组看过 {x['known']} 张，还有 {x['left']} 张没翻完。")
        add("cards", (x["id"], x["touched"]), x["course_id"], "接着翻记忆卡", reason,
            1, "翻一张", priority=62 if x["again"] else 58, after=when + (RETRY_DELAY if x["again"] else 600),
            expires=when + 10 * DAY, sort=when, activity=x["id"], location=x["location"])


class Plan:
    """A short-lived projection. No model requests, material copies, or background assignments."""

    def __init__(self, db, owner, now, *, manual=False, minutes=5, course=None, scope=None, only=None):
        self.db, self.owner, self.now = db, owner, now
        self.manual, self.minutes, self.course, self.only = manual, minutes, course, only
        self.scope = scope or {}
        self.settings = data = _stored_settings_map(db, owner)
        self.prefs = prefs = Settings.model_validate(data)
        self.zone = ZoneInfo(prefs.timezone)
        self.catalog = course_map(db, owner, now, prefs.timezone)
        self.muted = {k: v for k, v in data.get("muted_study_courses", {}).items() if k in self.catalog}
        self.hidden = {k for k, until in data.get("hidden_study_suggestions", {}).items() if until > now}
        self.items = []
        self.facts = None
        self.blocked = restricted(db, owner, now)
        self.records = {}
        self.quiet = quiet_until(prefs, now) > now
        if self.blocked or (not manual and self.quiet):
            return
        start = int(datetime.fromtimestamp(now, self.zone).replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
        self.records = {r.key: r for r in db.execute(select(appearances).where(
            appearances.c.owner == owner, appearances.c.expires > now)).mappings()}
        if not manual:
            # A suggestion can appear twice, including twice in one local day.
            # Count actual impressions, even if the user later snoozes the item.
            seen = [t for r in self.records.values() for t in (r.previous_seen, r.last_seen) if t]
            seen.extend(recent_opportunities(db, owner, min(start, now - 3600)))
            if sum(t >= start for t in seen) >= prefs.daily_limit or (seen and max(seen) > now - 3600):
                return
        scoped = any(self.scope.get(k) for k in ("asset_id", "recording_id", "note_id"))
        if prefs.review or only in ("draft", "retry", "cards"):
            self.facts = progress(db, owner, now, self.catalog, course=course, scope=self.scope)
            exercise_steps(self.facts, self.add)
        if only in ("draft", "retry", "cards") or scoped:
            return
        if prefs.review and manual and not only:
            from .learning_intent import enabled
            if enabled("STUDY_AUTO") and enabled("STUDY_GUIDE"):
                from .study_guide import current_activity, live_rows, pending
                for guide in live_rows(db, owner, now, course=course):
                    if guide.course_id in self.muted or guide.course_id not in self.catalog:
                        continue
                    item = current_activity(db, owner, guide)
                    if not item or not pending(item):
                        continue
                    if not item.draft:
                        when = guide.updated // 1000
                        if item.kind == "worked":
                            next_step = (item.answer or {}).get("revealed", 0) + 1
                            detail, action = f"上次的例题可以从第 {next_step} 步接着看。", "继续看例题"
                        else:
                            detail, action = f"第 {guide.step} 步的题还没交，原题保留着。", "继续作答"
                        self.add("guide", guide.current_run, guide.course_id, "接着上次复习",
                            detail, 2, action,
                            priority=80, sort=when, after=when, expires=guide.expires, activity=item.id)
                    break
        recent = reading(db, owner, data, now, self.catalog)
        if prefs.preview:
            upcoming(db, owner, now, self.catalog, self.zone, recent, self.add)
        if prefs.review:
            if recent:
                when = recent["when"]
                self.add("reading", (when, recent["source"]), recent["course_id"], recent["title"],
                    recent["reason"], 1, "回到原文", priority=45, after=when + 1800,
                    expires=when + 5 * DAY, sort=when, source=recent["source"])
            questions(db, owner, now, self.catalog, self.add)

    def add(self, kind, identity, cid, title, reason, minutes, action, *, priority, after, expires, sort,
            source=None, activity=None, legacy=None, prompt=None, location=None):
        if self.only and self.only != kind or self.course and self.course != cid:
            return
        if cid in self.muted or (cid and cid not in self.catalog) or minutes > self.minutes:
            return
        course = self.catalog.get(cid) or {}
        if expires <= self.now or (not self.manual and (after > self.now or not course.get("current", True))):
            return
        def key_for(value):
            return str(uuid5(NAMESPACE_URL, f"alan-suggestion:{self.owner}:{kind}:{value}"))
        key = key_for((cid, identity))
        if key in self.hidden or (legacy and key_for(legacy) in self.hidden):
            return
        record = self.records.get(key)
        if record:
            if record.decision == "dismiss" or (record.decision == "later" and record.until > self.now):
                return
            if not self.manual:
                if record.decision == "open" or record.seen >= 2 or record.until > self.now:
                    return
                priority -= 25 * record.seen
        item = dict(id=key, kind=kind, title=title, reason=reason, minutes=minutes, action=action,
                    course_id=cid, course=course.get("course"), term=course.get("term"), expires=expires)
        if source:
            item["source"] = {**source, "course_id": cid, "course": course.get("course")}
        if location:
            item["location"] = location
        self.items.append(dict(item=item, priority=priority, sort=sort, activity=activity, prompt=prompt))

    def pick(self, key=None, legacy=False):
        candidates = (x for x in self.items if (not key or key == x["item"]["id"])
                      and (not legacy or not x["activity"]))
        return max(candidates, key=lambda x: (x["priority"], x["sort"], x["item"]["id"]), default=None)

    def view(self, key=None):
        chosen = self.pick(key)
        result = dict(item=None, muted=[dict(id=k, course=self.catalog[k]["course"], term=self.catalog[k]["term"])
                                        for k in self.muted], restricted=self.blocked)
        if chosen:
            result["item"] = item = dict(chosen["item"])
            pack = page_pack(self.db, self.owner, item.get("source"))
            if pack:
                item["pack"] = pack
        return result


def practice_target(owner, chosen):
    if chosen["item"]["kind"] == "retry":
        return str(uuid5(NAMESPACE_URL, f"alan:repeat:{owner}:{chosen['activity']}"))
    return chosen["activity"]


def resume_activity(db, owner, chosen, now):
    parent = study.owned(db, owner, chosen["activity"], True)
    if chosen["item"]["kind"] != "retry":
        return study.live(db, parent)
    # Intentional blind reattempt. Opening on two clients must reuse the same blank
    # worksheet. In particular, never zero out the earlier answer or recycle its id.
    repeat = practice_target(owner, chosen)
    stmt = insert(activities).values(id=repeat, owner=owner, kind="quiz", source=parent.source,
        product=parent.product, recording_id=parent.recording_id, created=now * 1000,
        origin_run=parent.origin_run, variant_of=parent.variant_of or parent.id)
    db.execute(stmt.on_conflict_do_nothing(index_elements=[activities.c.id]))
    attempt = study.owned(db, owner, repeat, True)
    if attempt.answer is not None or (attempt.draft or {}).get("skipped"):
        raise HTTPException(409, UNAVAILABLE)
    return study.live(db, attempt)


def record(plan, chosen, action):
    db, owner, now = plan.db, plan.owner, plan.now
    item = chosen["item"]
    old = plan.records.get(item["id"])
    seen = old.seen if old else 0
    previous = old.previous_seen if old else None
    last = old.last_seen if old else 0
    if action == "seen":
        if old and (old.decision in ("open", "dismiss") or old.until > now or seen >= 2):
            return
        seen += 1
        previous = last or None
        last = now
    until = now + COOLDOWN if action == "seen" else now + 3 * 3600 if action == "later" else item["expires"]
    values = dict(seen=seen, previous_seen=previous, last_seen=last, decision=action, until=until,
                  expires=max(now + DAY, item["expires"]))
    db.execute(appearances.delete().where(appearances.c.owner == owner, appearances.c.expires <= now))
    stmt = insert(appearances).values(owner=owner, key=item["id"], **values)
    db.execute(stmt.on_conflict_do_update(index_elements=[appearances.c.owner, appearances.c.key], set_=values))


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["open", "seen", "later", "dismiss", "mute", "undo_later", "undo_dismiss"]
    anchor: UUID | None = None


@router.get("/agent/study-now")
def study_now(user: Principal, db: Db, manual: bool = False,
              minutes: int = Query(5, ge=1, le=60), key: UUID | None = None):
    plan = Plan(db, user.id, int(time.time()), manual=manual, minutes=minutes)
    return plan.view(str(key) if key else None)


def prior_activity(plan, key, anchor):
    """An old chat link can follow its own draft to the submitted answer.
    Never substitute another activity, even if it now ranks first."""
    if plan.blocked or not plan.facts:
        return None
    hint = plan.db.scalar(select(messages.c.data["study_now"]).select_from(
        messages.join(runs, runs.c.id == messages.c.run_id)
        .join(conversations, conversations.c.id == messages.c.conversation_id)
    ).where(runs.c.owner == plan.owner, runs.c.id == str(anchor), runs.c.state == "completed",
        runs.c.conversation_id == conversations.c.id, conversations.c.owner == plan.owner,
        ~conversations.c.archived, messages.c.role == "assistant",
        messages.c.data["study_now"]["id"].as_string() == key))
    target = (hint or {}).get("target")
    if not target:
        return None
    live = next((x for group in ("history", "drafts", "cards") for x in plan.facts[group]
                 if x["id"] == target), None)
    if not live or live["course_id"] in plan.muted:
        return None
    return study.live(plan.db, study.owned(plan.db, plan.owner, target))


def decide(db, owner, key, action, now, *, anchor=None):
    lock_owner(db, owner)
    # The client sends only the opaque version id. Resolve every link again here.
    plan = Plan(db, owner, now, manual=action != "seen")
    if action in ("undo_later", "undo_dismiss"):
        old = plan.records.get(key)
        if not old or old.decision not in ("undone", action.removeprefix("undo_")):
            raise HTTPException(409, "这条建议的设置已经改变。")
        if old.decision != "undone":
            db.execute(appearances.update().where(appearances.c.owner == owner,
                appearances.c.key == key).values(decision="undone", until=0))
        # The student explicitly asked to see this step again. Keep impression
        # counts and all other course controls intact.
        return {"ok": True, "restored": Plan(db, owner, now, manual=True).view(key)["item"]}
    chosen = plan.pick(key)
    if not chosen:
        old = plan.records.get(key)
        if action == "open" and anchor and not (old and old.decision in ("dismiss", "later")):
            if activity := prior_activity(plan, key, anchor):
                return {"ok": True, "activity": activity}
        if old and action in ("seen", "later", "dismiss") and old.decision == action:
            return {"ok": True}
        raise HTTPException(409, UNAVAILABLE)
    result = {"ok": True}
    item = chosen["item"]
    if action == "mute":
        if not item["course_id"]:
            raise HTTPException(422, "这条建议没有关联课程。")
        plan.muted[item["course_id"]] = now
        _write_settings_map(db, owner, {**plan.settings, "muted_study_courses": plan.muted})
        return result
    if action == "open":
        if chosen["activity"]:
            result["activity"] = resume_activity(db, owner, chosen, now)
        elif item.get("source"):
            result["source"] = item["source"]
        elif chosen["prompt"]:
            result["prompt"] = chosen["prompt"]
    record(plan, chosen, action)
    return result


@router.post("/agent/study-now/{key}")
def respond(key: UUID, body: Decision, user: Principal, db: Db):
    result = decide(db, user.id, str(key), body.action, int(time.time()), anchor=body.anchor)
    db.commit()
    return result


@router.post("/agent/study-now/courses/{course_id}/resume")
def unmute(course_id: UUID, user: Principal, db: Db):
    lock_owner(db, user.id)
    prefs = _stored_settings_map(db, user.id)
    if not db.scalar(select(courses.c.id).where(courses.c.owner == user.id, courses.c.id == str(course_id))):
        raise HTTPException(404, "课程已更新")
    prefs.get("muted_study_courses", {}).pop(str(course_id), None)
    _write_settings_map(db, user.id, prefs)
    db.commit()
    return {"ok": True}


# Older clients can open only a location or a question. Keep their actions usable.
def suggested_items(db, owner, now):
    chosen = Plan(db, owner, now).pick(legacy=True)
    if not chosen:
        return []
    item = chosen["item"]
    return [dict(id=item["id"], title=item["title"], reason=item["reason"],
                 source=item.get("source"), prompt=chosen["prompt"])]


@router.get("/advice/study-suggestions")
def suggestions(user: Principal, db: Db):
    return suggested_items(db, user.id, int(time.time()))


@router.delete("/advice/study-suggestions/{key}", status_code=204)
def dismiss(key: UUID, user: Principal, db: Db):
    decide(db, user.id, str(key), "dismiss", int(time.time()))
    db.commit()
