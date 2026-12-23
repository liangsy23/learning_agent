"""Optional next-day practice. Listing it has no chat, task or notification side effects."""
import time
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, update

from .advice_api import NewGoal, _stored_settings_map, store_goal
from .advice_policy import lock_owner
from .agent_native import pending_mastery_cards
from .agent_schema import ACTIVE_STATES, conversations, messages, runs
from .agent_store import create_conversation, enqueue
from .auth import Db, Principal
from .classroom_schema import courses
from .followup_evidence import course_source
from .followup_schema import attempts, practices, recommendations

router = APIRouter(prefix="/api/advice/recommendations", tags=["follow-up"])


class Appointment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    remind_at: int = Field(ge=1)


def query_for(owner):
    from .attempt_evidence import valid_run
    from .evidence_schema import changes
    withdrawn = select(changes.c.owner).where(changes.c.owner == owner,
        changes.c.evidence_id == "mastery:" + attempts.c.run_id,
        changes.c.correction["kind"].as_string().in_(["withdraw", "disputed"])).exists()
    return select(recommendations, courses.c.name.label("course"), attempts.c.topic,
        attempts.c.source, attempts.c.prompt, attempts.c.feedback, attempts.c.learner_answer).select_from(
        recommendations.join(attempts, attempts.c.run_id == recommendations.c.evidence_id)
        .join(courses, courses.c.id == attempts.c.course_id)).where(
            recommendations.c.owner == owner, attempts.c.owner == owner, courses.c.owner == owner,
            ~withdrawn, valid_run(owner, attempts.c.run_id, completed=False))


def retire_course_reviews(db, owner, course_id):
    """The course owner is locked. Keep practice transcripts and unrelated goals."""
    from .advice_api import _write_settings_map
    keys = set(db.scalars(query_for(owner).with_only_columns(recommendations.c.id)
                          .where(attempts.c.course_id == course_id)))
    if not keys:
        return
    practice_sessions = select(practices.c.conversation_id).where(practices.c.recommendation_id.in_(keys))
    db.execute(update(conversations).where(conversations.c.owner == owner,
               conversations.c.id.in_(practice_sessions)).values(archived=True))
    prefs = _stored_settings_map(db, owner)
    goals = prefs.get("goals", [])
    retained = goals_after_course_removal(goals, keys)
    if retained != goals:
        prefs["goals"] = retained
        _write_settings_map(db, owner, prefs)


def goals_after_course_removal(goals, keys):
    retained = []
    for goal in goals:
        if goal.get("recommendation_id") not in keys:
            retained.append(goal)
        elif goal.get("completed"):
            past = {k: v for k, v in goal.items() if k not in {"recommendation_id", "android_ack"}}
            retained.append({**past, "remind_at": None})
    return retained


def owned_item(db, owner, key):
    lock_owner(db, owner)
    row = db.execute(query_for(owner).where(recommendations.c.id == str(key))
                     .with_for_update(of=recommendations)).mappings().first()
    from .attempt_evidence import personal_history
    if not row or not personal_history(db, owner) or not course_source(db, owner, row.source):
        raise HTTPException(404, "这条复习推荐已不可用")
    return row


def view(row, history):
    return dict(id=row.id, title=row.topic, course=row.course, source=row.source,
                reason="上次练到这里时有一道题没做对，可以换个条件再试一下。",
                available_at=row.available_at, state="reviewed" if history else row.state,
                conversation_id=row.graded_conversation if history else row.practice_id, goal_id=row.goal_id,
                graded_at=row.graded_at if history else None)


@router.get("")
def list_items(user: Principal, db: Db, history: bool = False):
    from .attempt_evidence import personal_history
    if not personal_history(db, user.id):
        return []
    query = query_for(user.id)
    if history:
        # One row per completed exercise. A later attempt on the same recommendation
        # must leave the earlier question and the student's reasoning accessible.
        graded = select(practices.c.recommendation_id, practices.c.conversation_id.label("graded_conversation"),
                        func.max(attempts.c.graded_at).label("graded_at")).select_from(
            practices.join(conversations, conversations.c.id == practices.c.conversation_id)
            .join(runs, runs.c.conversation_id == conversations.c.id)
            .join(attempts, attempts.c.run_id == runs.c.id)).where(
                conversations.c.owner == user.id, conversations.c.archived.is_(False),
                runs.c.owner == user.id, attempts.c.owner == user.id
            ).group_by(practices.c.recommendation_id, practices.c.conversation_id).subquery()
        query = query.join(graded, graded.c.recommendation_id == recommendations.c.id).add_columns(
            graded.c.graded_conversation, graded.c.graded_at).order_by(graded.c.graded_at.desc(), graded.c.graded_conversation)
    else:
        query = query.where(recommendations.c.goal_id.is_(None),
                            recommendations.c.state.in_(("available", "practicing")),
                            recommendations.c.available_at <= int(time.time())).order_by(
                                recommendations.c.available_at.desc(), recommendations.c.id)
    rows = db.execute(query).mappings()
    return [view(row, history) for row in rows if course_source(db, user.id, row.source)]


def require_visible(row):
    if row.state not in ("available", "practicing") or row.available_at > int(time.time()):
        raise HTTPException(409, "这条推荐的状态已更新，请刷新")


@router.get("/{key}")
def recommendation_details(key: UUID, user: Principal, db: Db):
    row = owned_item(db, user.id, key)
    return {"source": row.source, "title": row.topic}


@router.post("/{key}/ignore")
def ignore(key: UUID, user: Principal, db: Db):
    row = owned_item(db, user.id, key)
    if row.state != "ignored":
        require_visible(row)
        db.execute(update(recommendations).where(recommendations.c.id == row.id).values(state="ignored"))
    db.commit()
    return {"state": "ignored"}


@router.post("/{key}/schedule")
def schedule(key: UUID, body: Appointment, user: Principal, db: Db):
    row = owned_item(db, user.id, key)
    if row.goal_id:
        existing = next((g for g in _stored_settings_map(db, user.id).get("goals", [])
                         if g.get("id") == row.goal_id), None)
        if existing:
            return existing
        raise HTTPException(409, "此前的提醒已取消")
    require_visible(row)
    goal = store_goal(db, user.id, NewGoal(title=row.topic, course=row.course,
        remind_at=body.remind_at, steps=["做一道变式题"]), recommendation_id=row.id)
    db.execute(update(recommendations).where(recommendations.c.id == row.id)
               .values(goal_id=goal["id"], state="scheduled"))
    db.commit()
    return goal


@router.post("/{key}/start")
def start(key: UUID, user: Principal, db: Db):
    row = owned_item(db, user.id, key)
    if row.state not in ("scheduled", "practicing"):
        require_visible(row)
    cid = row.practice_id
    if cid:
        conversation = db.execute(select(conversations).where(conversations.c.id == cid,
            conversations.c.owner == user.id).with_for_update()).mappings().one()
        if conversation.archived:
            raise HTTPException(409, "请先在历史中恢复这次练习")
        latest = db.execute(select(runs).where(runs.c.conversation_id == cid)
                            .order_by(runs.c.created.desc(), runs.c.id.desc()).limit(1)).mappings().one()
        data = db.scalars(select(messages.c.data).where(messages.c.conversation_id == cid)
                          .order_by(messages.c.ordinal))
        if latest.state in ACTIVE_STATES or pending_mastery_cards(data):
            return {"conversation_id": cid, "run_id": latest.id}
    else:
        cid = str(uuid4())
        create_conversation(db, user.id, cid, ("复习 · " + row.topic)[:200])
        db.execute(practices.insert().values(conversation_id=cid, recommendation_id=row.id))
    payload = {"config": {}, "language": "zh", "source": row.source, "material_scope": "page",
               "practice_context": {"topic": row.topic, "original_question": row.prompt,
                                    "previous_answer": row.learner_answer, "feedback": row.feedback}}
    run, _ = enqueue(db, user.id, cid, uuid4(), "围绕上次卡住的地方，出一道换了条件的变式题让我自己做。",
                     "deeptutor", "mastery_path", payload)
    db.execute(update(recommendations).where(recommendations.c.id == row.id)
               .values(practice_id=cid, state="practicing"))
    db.commit()
    return {"conversation_id": cid, "run_id": run.id}
