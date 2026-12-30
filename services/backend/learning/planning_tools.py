"""Let the student's own interactive planning agent edit existing commitments."""
from datetime import datetime, timedelta
import re
import time
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Request
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import select

from .advice_api import UpdateGoal, _stored_settings_map, _write_settings_map, update_goal
from .advice_policy import lock_owner, settings
from .auth import Db
from .classroom_schema import courses, lessons
from .db import Asset, User
from .exam_schema import exams
from .learning_tools import runtime_owner

router = APIRouter(prefix="/internal/runtime/plan")


def scheduled_classes(db, owner, now, zone):
    end = (now + timedelta(days=3)).replace(hour=0, minute=0, second=0, microsecond=0)
    rows = db.execute(select(courses.c.name, lessons.c.starts, lessons.c.ends).select_from(
        lessons.join(courses, courses.c.id == lessons.c.course_id)).where(lessons.c.owner == owner,
            courses.c.owner == owner, ~lessons.c.cancelled, lessons.c.ends > now.timestamp(),
            lessons.c.starts < end.timestamp()).order_by(lessons.c.starts))
    return [dict(course=r.name, start=datetime.fromtimestamp(r.starts, zone).isoformat(timespec="minutes"),
                 end=datetime.fromtimestamp(r.ends, zone).isoformat(timespec="minutes")) for r in rows]


def study_window(db, owner):
    zone = ZoneInfo(settings(db, owner).timezone)
    now = datetime.fromtimestamp(time.time(), zone)
    return {"now": now.isoformat(timespec="minutes"), "timezone": zone.key,
            "scheduled_classes": scheduled_classes(db, owner, now, zone),
            "free_time": "课表仅证明列出的时间已占用。课表以外的可学习时段需以学生亲口确认的时间为准。"}


def corrected_exam_priorities(db, owner, scope=None):
    """Only completed, teacher-corrected exams can guide a later planning turn."""
    query = select(exams.c.topic, exams.c.calibration).where(
        exams.c.owner == owner, exams.c.state == "graded", exams.c.calibration.is_not(None))
    if scope:
        query = query.where(exams.c.source["course_id"].as_string()==str(scope))
    rows = db.execute(query.order_by(exams.c.started_at.desc()).limit(3))
    priorities = []
    for topic, calibration in rows:
        if not calibration:
            continue
        item = {"topic": topic[:200], "next_step": calibration["next_step"], "explanation": calibration["explanation"]}
        source = calibration["teacher"].get("source") or {}
        if source.get("asset_id") and calibration.get("source_excerpt"):
            # A deleted source must not be quoted as a currently readable page.
            if db.scalar(select(Asset.id).where(Asset.owner == owner, Asset.id == source["asset_id"])):
                item["marked_page"] = calibration["source_excerpt"]
        priorities.append(item)
    return priorities


def requested_exam_result(db, run):
    """Read the student's actual sealed paper when they ask about their recent marking."""
    text = run["text"]
    if not (re.search(r"卷|考试|模考|自测", text)
            and re.search(r"失分|扣分|丢分|哪里没做对|错在哪|批改|哪.{0,4}错|成绩|几分|复盘|一分(?:也|都)?没|[零0]\s*分|没拿到分", text)):
        return None
    now = run["created"] // 1000
    recent = select(exams).where(exams.c.owner == run["owner"], exams.c.started_at <= now,
        exams.c.state != "replaced", exams.c.delivery["mode"].as_string().is_distinct_from("practice"))
    from .agent_schema import course_scope
    if scope := course_scope(run.get("payload") or {}):
        recent = recent.where(exams.c.source["course_id"].as_string() == str(scope))
    if re.search("刚|今天|今晚", text):
        zone = ZoneInfo(settings(db, run["owner"]).timezone)
        start = datetime.fromtimestamp(now, zone).replace(hour=0, minute=0, second=0, microsecond=0)
        recent = recent.where(exams.c.started_at >= int(start.timestamp()))
    row = db.execute(recent.order_by(exams.c.started_at.desc()).limit(1)).mappings().first()
    if not row or row.state != "graded" or not row.result:
        return None
    original = (run.get("payload") or {}).get("study_action", {}).get("kind") == "paper_zero"
    return {"topic":row.topic[:200], "score":row.result["total"], "maximum":row.result["max_points"],
        "marked_answers":[{"question":q["prompt"][:280], "student_answer":answer if original else answer[:450],
            "points":item["points"], "maximum":item["max_points"], "feedback":item["feedback"][:350]}
            for q,answer,item in zip(row.paper,row.answers,row.result["items"])][:None if original else 12]}


@router.get("")
def read_plan(request: Request, db: Db):
    owner = runtime_owner(request, db)
    prefs = settings(db, owner)
    return {"subject": owner, **study_window(db, owner), "rest_until": prefs.rest_until,
            "corrected_exam_priorities": corrected_exam_priorities(db, owner), "goals": [
                {k: g.get(k) for k in ("id", "title", "course", "due_label", "remind_at", "paused")}
                for g in _stored_settings_map(db, owner).get("goals", []) if not g.get("completed")]}


class Reschedule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    goal_id: UUID
    expected_time: int = Field(ge=0)
    when: AwareDatetime


@router.post("/reschedule")
def reschedule(body: Reschedule, request: Request, db: Db):
    owner = runtime_owner(request, db)
    lock_owner(db, owner)
    goal = next((g for g in _stored_settings_map(db, owner).get("goals", [])
                 if g.get("id") == str(body.goal_id)), None)
    if not goal or goal.get("completed"):
        raise HTTPException(404, "这个待办已不存在")
    target = int(body.when.timestamp())
    if goal.get("remind_at") != target:
        if (goal.get("remind_at") or 0) != body.expected_time:
            raise HTTPException(409, "提醒已由另一端改动，请重新读取")
        goal = update_goal(body.goal_id, UpdateGoal(remind_at=target), db.get(User, owner), db)
    return {"subject": owner, "reminder": goal}


class Rest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    days: int = Field(ge=0, le=366, description="0 表示学生明确恢复提醒")


def stated_rest_days(text):
    """Recognize a direct reminder command, leaving discussion to the tutor."""
    text = re.sub(r'“[^”]*”|「[^」]*」|‘[^’]*’|"[^"]*"', "", text)
    if re.search(r"别改|不要改|不要设置|别设置|不要执行|不用执行|只是说说|只是问|算了|除外|除了|照常提醒|翻译|改写|举例|假设|转述", text):
        return None
    duration = r"(?P<n>\d{1,3}|[一二两三四五六七八九十]{1,3})(?P<unit>天|周)"
    verb = r"(?:暂停|停止|停掉|停|关闭|不用|不要|别|不需要)"
    reminder = r"(?:再)?(?:给我)?(?:发)?(?:学习)?提醒(?:我)?(?:学习)?"
    prefix = r"(?:请|麻烦)?(?:你)?(?:帮我)?(?:接下来|未来|这)?"
    # “一天我想休息，请停学习提醒” expresses one duration and one action.
    text = re.sub("("+duration+r")(?:内)?(?:我)?(?:想|要|打算)?(?:先)?休息(?:一下)?[，,]\s*(?:请|麻烦)?(?:你)?"+verb,
                  r"\1暂停", text)
    forms = [prefix + form for form in (
        duration + verb + reminder, verb + reminder + duration, verb + duration + r"(?:的)?" + reminder)]
    numbers = dict(zip("一二三四五六七八九", range(1, 10))) | {"两": 2}
    found = set()
    for sentence in re.findall(r"[^。；！!？?\n]+[。；！!？?]?", text):
        if sentence.endswith(("?", "？")) or re.search(r"如果|假如|要是|举例|比如|能不能|是否|我不想|不希望暂停|他说|她说", sentence):
            continue
        for clause in re.split(r"[,，]", sentence.rstrip("。；！!")):
            for form in forms:
                match = re.fullmatch(form, clause.strip())
                if not match:
                    continue
                raw = match["n"]
                if raw.isdigit():
                    days = int(raw)
                elif "十" in raw:
                    tens, _, ones = raw.partition("十")
                    if (tens and tens not in numbers) or (ones and ones not in numbers):
                        continue
                    days = numbers.get(tens, 1) * 10 + numbers.get(ones, 0)
                else:
                    days = numbers.get(raw, 0)
                days *= 7 if match["unit"] == "周" else 1
                if 1 <= days <= 366:
                    found.add(days)
    return found.pop() if len(found) == 1 else None


def store_rest(db, owner, days):
    lock_owner(db, owner)
    store = _stored_settings_map(db, owner)
    now = int(time.time())
    local = datetime.fromtimestamp(now, ZoneInfo(settings(db, owner).timezone))
    # Repeat requests on the same local day retain the original return time.
    signature = [local.date().isoformat(), days]
    if days == 0 and store.get("rest_until", 0) <= now:
        return {"subject": owner, "rest_until": store.get("rest_until", 0), "active": False}
    if store.get("rest_request") != signature:
        store["rest_request"] = signature
        store["rest_until"] = int((local + timedelta(days=days)).timestamp())
        _write_settings_map(db, owner, store)
    return {"subject": owner, "rest_until": store["rest_until"], "active": store["rest_until"] > now,
            "resume_local": datetime.fromtimestamp(store["rest_until"], local.tzinfo).isoformat(timespec="minutes")}


@router.post("/rest")
def rest(body: Rest, request: Request, db: Db):
    receipt = store_rest(db, runtime_owner(request, db), body.days)
    db.commit()
    return receipt
