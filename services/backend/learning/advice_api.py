from .reply_style import clean_reply
import time
from typing import Literal
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert

from .advice_policy import Settings, lock_owner, quiet_until, settings
from .advice_schema import deliveries, jobs, outbox, preferences
from .auth import Db, Principal

router = APIRouter(prefix="/api/advice")


def _stored_settings_map(db, owner: str) -> dict:
    return dict(
        db.scalar(select(preferences.c.settings).where(preferences.c.owner == owner))
        or {}
    )


def _write_settings_map(db, owner: str, payload: dict):
    stmt = insert(preferences).values(owner=owner, settings=payload)
    db.execute(
        stmt.on_conflict_do_update(
            index_elements=["owner"], set_={"settings": stmt.excluded.settings}
        )
    )


@router.get("/settings")
def get_settings(user: Principal, db: Db):
    return settings(db, user.id)


@router.put("/settings")
def configure(body: Settings, user: Principal, db: Db):
    lock_owner(db, user.id)
    merged = _stored_settings_map(db, user.id)
    # Existing clients send the notification form without the separate rest
    # period. Saving its daily hours must preserve a rest requested in chat.
    merged.update(body.model_dump(exclude={"rest_until"}))
    _write_settings_map(db, user.id, merged)
    now = int(time.time())
    for kind in ("preview", "review"):
        if not getattr(body, kind):
            ids = select(jobs.c.id).where(jobs.c.owner == user.id, jobs.c.kind == kind)
            db.execute(
                update(outbox)
                .where(
                    outbox.c.job_id.in_(ids),
                    outbox.c.state.in_(["scheduled", "published"]),
                )
                .values(state="cancelled")
            )
    db.execute(
        update(jobs)
        .where(jobs.c.owner == user.id, jobs.c.state == "skipped")
        .values(due=now)
    )
    db.commit()
    return settings(db, user.id)


class GoalStep(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str = Field(min_length=1, max_length=160)
    done: bool = False


class NewGoal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=160)
    course: str = Field(default="", max_length=120)
    due_label: str = Field(default="", max_length=60)
    remind_at: int | None = Field(default=None, ge=1)
    steps: list[str] = Field(default_factory=list, max_length=6)
    repeat_days: int | None = Field(default=None, ge=1, le=365)


class UpdateGoal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=160)
    remind_at: int | None = Field(default=None, ge=1)
    paused: bool | None = None
    completed: bool | None = None
    step_index: int | None = Field(default=None, ge=0, lt=6)
    done: bool | None = None


@router.get("/goals")
def list_goals(user: Principal, db: Db):
    raw = _stored_settings_map(db, user.id).get("goals")
    return raw if isinstance(raw, list) else []


@router.post("/goals", status_code=201)
def create_goal(body: NewGoal, user: Principal, db: Db):
    lock_owner(db, user.id)
    goal = store_goal(db, user.id, body)
    db.commit()
    return goal


def store_goal(db, owner, body: NewGoal, recommendation_id=None, key=None):
    """The caller holds the owner lock and commits all linked state together."""
    store = _stored_settings_map(db, owner)
    goals = list(store.get("goals") or [])
    if key and (existing := next((g for g in goals if g["id"] == key), None)):
        return existing
    if len(goals) >= 30:
        raise HTTPException(422, "跟进目标数量已达上限，请先清理已完成项")
    if not body.title.strip():
        raise HTTPException(422, "请输入要跟进的事情")
    if body.remind_at and body.remind_at <= int(time.time()):
        raise HTTPException(422, "请选择未来的提醒时间")
    step_labels = [s.strip() for s in body.steps if s.strip()]
    goal = {
        "id": key or str(uuid4()),
        "title": body.title.strip(),
        "course": body.course.strip(),
        "due_label": body.due_label.strip(),
        "created": int(time.time()),
        "remind_at": body.remind_at,
        "paused": False,
        "completed": False,
        "steps": [{"label": s, "done": False} for s in step_labels[:6]],
    }
    if body.repeat_days:
        goal["repeat_days"] = body.repeat_days
        goal["repeat_timezone"] = settings(db, owner).timezone
    if recommendation_id:
        goal["recommendation_id"] = recommendation_id
    store["goals"] = [goal, *goals]
    _write_settings_map(db, owner, store)
    return goal


@router.patch("/goals/{goal_id}")
def update_goal(goal_id: UUID, body: UpdateGoal, user: Principal, db: Db):
    lock_owner(db, user.id)
    store = _stored_settings_map(db, user.id)
    goals = list(store.get("goals") or [])
    key = str(goal_id)
    target = next((g for g in goals if g.get("id") == key), None)
    if not target:
        raise HTTPException(404, "跟进目标不存在")
    for field in ("title", "remind_at", "paused", "completed"):
        if field in body.model_fields_set:
            value=getattr(body,field)
            if field=="title" and (value is None or not value.strip()):
                raise HTTPException(422,"请输入要跟进的事情")
            if field=="remind_at":
                if value is not None and value<=int(time.time()):
                    raise HTTPException(422,"请选择未来的提醒时间")
                target.pop("android_ack",None)
            target[field]=value.strip() if field=="title" else value
    steps = list(target.get("steps") or [])
    if body.step_index is not None:
        if body.step_index >= len(steps):
            raise HTTPException(422, "步骤序号超出范围")
        next_done = (
            body.done
            if body.done is not None
            else not bool(steps[body.step_index].get("done"))
        )
        steps[body.step_index] = {**steps[body.step_index], "done": next_done}
    elif body.done is not None:
        steps = [{**s, "done": body.done} for s in steps]
    target["steps"] = steps
    store["goals"] = goals
    _write_settings_map(db, user.id, store)
    db.commit()
    return target


@router.delete("/goals/{goal_id}", status_code=204)
def delete_goal(goal_id: UUID, user: Principal, db: Db):
    lock_owner(db, user.id)
    store = _stored_settings_map(db, user.id)
    key = str(goal_id)
    before = list(store.get("goals") or [])
    after = [g for g in before if g.get("id") != key]
    if len(after) == len(before):
        raise HTTPException(404, "跟进目标不存在")
    store["goals"] = after
    _write_settings_map(db, user.id, store)
    from .followup_schema import recommendations
    db.execute(update(recommendations).where(recommendations.c.owner == user.id,
        recommendations.c.goal_id == key, recommendations.c.state == "scheduled").values(state="ignored"))
    db.commit()


def listing(owner, now):
    return (
        select(outbox, jobs.c.reason, jobs.c.kind, jobs.c.lesson_id, jobs.c.expires)
        .join(jobs, jobs.c.id == outbox.c.job_id)
        .where(outbox.c.owner == owner, jobs.c.expires > now)
    )


@router.get("/unread")
def unread(user: Principal, db: Db):
    count = (
        listing(user.id, int(time.time()))
        .where(outbox.c.state == "published")
        .with_only_columns(func.count(outbox.c.id))
    )
    return {"count": db.scalar(count)}


@router.get("/inbox")
def inbox(user: Principal, db: Db):
    query = listing(user.id, int(time.time())).where(
        outbox.c.state.in_(["published", "seen", "ignored"])
    )
    return [
        {**dict(row), "body": clean_reply(row.body)}
        for row in db.execute(query.order_by(outbox.c.published.desc())).mappings()
    ]


@router.get("/decisions")
def decisions(user: Principal, db: Db):
    stmt = (
        select(
            jobs.c.id,
            jobs.c.kind,
            jobs.c.lesson_id,
            jobs.c.state,
            jobs.c.reason,
            jobs.c.due,
            jobs.c.expires,
            outbox.c.state.label("delivery"),
            outbox.c.acknowledged,
        )
        .outerjoin(outbox, outbox.c.job_id == jobs.c.id)
        .where(jobs.c.owner == user.id, jobs.c.reason != "")
        .order_by(jobs.c.expires.desc())
        .limit(50)
    )
    return [dict(row) for row in db.execute(stmt).mappings()]


@router.get("/android")
def pending(user: Principal, db: Db):
    now = int(time.time())
    p = settings(db, user.id)
    if not p.android or quiet_until(p, now) > now:
        return []
    rows = db.execute(
        listing(user.id, now).where(
            outbox.c.state == "published", outbox.c.channel == "both"
        )
    ).mappings()
    return [
        {
            "id": r.id,
            "edition": r.edition,
            "course": r.course,
            "kind": r.kind,
            "expires": r.expires,
            "acknowledged": r.acknowledged is not None,
        }
        for r in rows
        if getattr(p, r.kind)
    ]


class Change(BaseModel):
    action: Literal["seen", "ignore", "later", "ack"]
    edition: int = Field(ge=1)


@router.post("/{key}/action")
def act(key: UUID, body: Change, user: Principal, db: Db):
    lock_owner(db, user.id)
    now = int(time.time())
    row = (
        db.execute(listing(user.id, now).where(outbox.c.id == str(key)))
        .mappings()
        .first()
    )
    if not row:
        raise HTTPException(404, "建议已到期或不存在")
    if body.edition != row.edition:
        raise HTTPException(409, "建议已更新，请刷新")
    if body.action == "ack":
        if row.state == "published" and row.acknowledged is None:
            db.execute(
                update(outbox).where(outbox.c.id == row.id).values(acknowledged=now)
            )
            db.execute(
                update(deliveries)
                .where(
                    deliveries.c.message_id == row.id,
                    deliveries.c.edition == row.edition,
                )
                .values(android_ack=now)
            )
    elif (body.action, row.state) not in (("seen", "seen"), ("ignore", "ignored")):
        if row.state != "published":
            raise HTTPException(409, "这条建议已经处理")
        values = {"state": "seen" if body.action == "seen" else "ignored"}
        if body.action == "later":
            if now + 3600 >= row.expires:
                raise HTTPException(409, "一小时后建议已到期")
            values = dict(
                state="scheduled",
                available=now + 3600,
                edition=row.edition + 1,
                acknowledged=None,
            )
        db.execute(update(outbox).where(outbox.c.id == row.id).values(**values))
    db.commit()
    return {"id": row.id}


@router.get("/reminders/android")
def pending_reminders(user: Principal, db: Db):
    now=int(time.time())
    p=settings(db,user.id)
    if not p.android or quiet_until(p,now)>now:
        return []
    return [{"id":g["id"],"edition":g["remind_at"],"kind":"reminder","course":g["title"],"body":g["title"],"expires":g["remind_at"]+7*86400,"acknowledged":bool(g.get("android_ack"))}
        for g in _stored_settings_map(db,user.id).get("goals",[]) if g.get("remind_at") and p.rest_until<=g["remind_at"]<=now<g["remind_at"]+7*86400 and not g.get("paused") and not g.get("completed")]

class ReminderAck(BaseModel):
    edition: int

@router.post("/reminders/{goal_id}/ack", status_code=204)
def acknowledge_reminder(goal_id: UUID, body: ReminderAck, user: Principal, db: Db):
    lock_owner(db,user.id)
    data=_stored_settings_map(db,user.id)
    goal=next((g for g in data.get("goals",[]) if g["id"]==str(goal_id)),None)
    if not goal:
        raise HTTPException(404,"事项不存在")
    if goal.get("remind_at")!=body.edition or body.edition>int(time.time()) or goal.get("paused") or goal.get("completed"):
        raise HTTPException(409,"提醒已变更")
    now = int(time.time())
    if goal.get("repeat_days"):
        zone = ZoneInfo(goal.get("repeat_timezone", settings(db, user.id).timezone))
        due = datetime.fromtimestamp(body.edition, zone)
        current = datetime.fromtimestamp(now, zone)
        interval = goal["repeat_days"]
        elapsed_days = (current.date() - due.date()).days
        following = due + timedelta(days=max(1, elapsed_days // interval) * interval)
        if following <= current:
            following += timedelta(days=interval)
        goal["remind_at"] = int(following.timestamp())
        goal.pop("android_ack", None)
    else:
        goal["android_ack"]=now
    _write_settings_map(db,user.id,data)
    db.commit()
