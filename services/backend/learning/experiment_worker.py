"""Asynchronous, message-scoped opportunity selection. No model in chat finish or a GET."""

import asyncio
import logging
from uuid import uuid4

from sqlalchemy import or_, select, update
from sqlalchemy.dialects.postgresql import insert

from . import attempt_evidence, experiment_catalog as catalog, experiment_choice as choice
from .advice_policy import delivery_time, lock_owner, quiet_until, settings
from .advice_schema import preferences
from .agent_schema import conversations, messages, native_sessions, runs
from .agent_store import now_ms
from .db import Binding, sessions
from .experiment_schema import opportunities as offers
from .learning_skills import digest
from .library_schema import pages
from .personal_teaching import current_source
from .study_progress import restricted
from .workspace_schema import activities, appearances

DAY = 86400000
VISIBLE = ("offered", "later", "predict", "lab", "transfer", "done")
CLOSED = ("skipped", "dismissed")
FAILURES = (
    "study_issue",
    "study_retry",
    "guide_retry",
    "page_fallback",
    "material_pending",
    "study_resumed",
    "guide_material",
    "page_wait",
    "guide_recall_ref",
)
log = logging.getLogger("uvicorn.error")


def eligible(run, data):
    p = run.payload
    return (
        run.engine == "qwenpaw"
        and run.capability == "chat"
        and not run.cancel_requested
        and not p.get("assessment_rule")
        and p.get("teaching_stage") != "probe"
        and not any(data.get(k) for k in FAILURES)
        and not choice.blocked(run.text)
    )


def enqueue(db, run, message, reason):
    stamp = now_ms()
    db.execute(
        insert(offers)
        .values(
            id=str(uuid4()),
            owner=run.owner,
            run_id=run.id,
            conversation_id=run.conversation_id,
            message_id=message,
            reason=reason,
            state="pending",
            revision=0,
            created=stamp,
            expires=stamp + 300000,
            kept=False,
            version=catalog.VERSION,
            plan={},
            progress={},
        )
        .on_conflict_do_nothing(index_elements=[offers.c.message_id])
    )


def after_reply(db, run, message, data):
    if (
        not message
        or not eligible(run, data)
        or data.get("activity_ids")
        or data.get("study_guide")
        or run.payload.get("practice")
        or run.payload.get("study_action")
        or run.payload.get("study_skill")
    ):
        return
    if reason := choice.trigger(run.text):
        enqueue(db, run, message, reason)


def completed_group(db, owner, run_id, ids):
    rows = (
        db.execute(
            select(activities).where(
                activities.c.id.in_(ids), activities.c.owner == owner, activities.c.origin_run == run_id
            )
        )
        .mappings()
        .all()
    )
    if not ids or len(rows) != len(ids):
        return []
    quizzes = []
    for row in rows:
        if row.kind != "quiz":
            # Other steps may still need student work. Avoid a premature invitation.
            return []
        answer = row.answer or {}
        if (
            not row.answered_at
            or answer.get("correct") is not True
            or answer.get("choice") != row.product.get("correct")
            or (row.reflection or {}).get("kind") in ("disputed", "guess")
            or answer.get("assistance") == "guess"
        ):
            return []
        quizzes.append(row)
    return sorted(quizzes, key=lambda r: r.id)


def after_answer(db, activity):
    if not activity.origin_run:
        return
    # Serialize the last two simultaneous submissions in one practice set.
    run = (
        db.execute(
            select(runs)
            .where(
                runs.c.id == activity.origin_run, runs.c.owner == activity.owner, runs.c.state == "completed"
            )
            .with_for_update()
        )
        .mappings()
        .first()
    )
    if not run:
        return
    message = (
        db.execute(
            select(messages).where(
                messages.c.run_id == run.id,
                messages.c.conversation_id == run.conversation_id,
                messages.c.role == "assistant",
            )
        )
        .mappings()
        .first()
    )
    if not message or not eligible(run, message.data) or message.data.get("study_guide"):
        return
    ids = message.data.get("activity_ids", [])
    if activity.id in ids and completed_group(db, run.owner, run.id, ids):
        enqueue(db, run, message.id, "quiz")


def allowed(db, row, now, *, publish=False):
    """respect course muting, concurrent assessments, the daily budget and quiet hours"""
    owner = row.owner
    if (
        row.state in CLOSED
        or row.expires <= now
        or row.version != catalog.VERSION
        or restricted(db, owner, now // 1000)
    ):
        return False
    prefs = settings(db, owner)
    raw = db.scalar(select(preferences.c.settings).where(preferences.c.owner == owner)) or {}
    if row.course_id and row.course_id in raw.get("muted_study_courses", {}):
        return False
    if row.state in ("pending", "running", "offered"):
        if not prefs.review or quiet_until(prefs, now // 1000) > now // 1000:
            return False
    if publish:
        if delivery_time(db, owner, prefs, now // 1000) > now // 1000:
            return False
        # A previous unsolicited study card also occupies the cooldown window.
        last = db.scalar(
            select(appearances.c.last_seen)
            .where(appearances.c.owner == owner, appearances.c.last_seen > now // 1000 - 3600)
            .limit(1)
        )
        prior = db.scalar(
            select(offers.c.id).where(offers.c.owner == owner, offers.c.offered_at > now - 3600000).limit(1)
        )
        if last or prior:
            return False
    return True


def main_work_pending(db, row, message):
    """Do not interrupt a newer turn or assume the previous practice was completed."""
    later = db.execute(
        select(messages.c.role, messages.c.data)
        .where(messages.c.conversation_id == row.conversation_id, messages.c.ordinal > message.ordinal)
        .order_by(messages.c.ordinal.desc())
        .limit(1)
    ).first()
    if later and (
        row.reason != "quiz"
        or later.role != "assistant"
        or later.data.get("study_receipt") not in message.data.get("activity_ids", [])
    ):
        return True
    if row.reason == "quiz":
        return False
    prior = db.execute(
        select(messages.c.data, messages.c.run_id)
        .where(
            messages.c.conversation_id == row.conversation_id,
            messages.c.role == "assistant",
            messages.c.ordinal < message.ordinal,
        )
        .order_by(messages.c.ordinal.desc())
        .limit(1)
    ).first()
    if not prior:
        return False
    if any(prior.data.get(key) for key in FAILURES):
        return True
    if prior.data.get("teaching_ref"):
        from .teaching_schema import decisions

        state = db.scalar(
            select(decisions.c.stage).where(
                decisions.c.owner == row.owner, decisions.c.run_id == prior.run_id
            )
        )
        if state not in ("resume", "skip"):
            return True
    quizzes = prior.data.get("activity_ids")
    return bool(quizzes and not completed_group(db, row.owner, prior.run_id, quizzes))


def current(db, row, now, *, publish=False):
    """Re-resolve the exact original anchor, including later corrections and unbinding."""
    from .teaching_api import active

    if not allowed(db, row, now, publish=publish):
        return None
    run = (
        db.execute(
            select(runs)
            .join(conversations, runs.c.conversation_id == conversations.c.id)
            .where(
                runs.c.id == row.run_id,
                runs.c.owner == row.owner,
                runs.c.conversation_id == row.conversation_id,
                conversations.c.owner == row.owner,
                ~conversations.c.archived,
                runs.c.state == "completed",
            )
        )
        .mappings()
        .first()
    )
    message = (
        db.execute(
            select(messages).where(
                messages.c.id == row.message_id,
                messages.c.role == "assistant",
                messages.c.run_id == row.run_id,
                messages.c.conversation_id == row.conversation_id,
            )
        )
        .mappings()
        .first()
    )
    if not run or not message or not message.text or not eligible(run, message.data) or not active(db, run):
        return None
    if publish and main_work_pending(db, row, message):
        return None
    origin = db.scalar(
        select(native_sessions.c.origin)
        .join(Binding, Binding.owner == row.owner)
        .where(
            native_sessions.c.id == run.native_ref,
            native_sessions.c.conversation_id == row.conversation_id,
            native_sessions.c.engine == "qwenpaw",
            native_sessions.c.origin == Binding.qwenpaw,
        )
    )
    if not origin:
        return None
    question = ""
    source = current_source(db, run)
    dependencies = []
    if row.reason == "quiz":
        items = completed_group(db, row.owner, run.id, message.data.get("activity_ids", []))
        if not items:
            return None
        for item in items:
            records = attempt_evidence.project(db, row.owner, key="quiz:" + item.id, kinds=("quiz",))
            if not records or records[0]["state"] in ("guess", "disputed"):
                return None
            original = records[0]
            dependencies.append(original["fingerprint"])
            anchor = attempt_evidence.location(item.source)
            if not source:
                source = dict(anchor, course_id=original["course_id"])
            if (
                not original["course_id"]
                or source["course_id"] != original["course_id"]
                or (anchor.get("asset_id") and source.get("asset_id") != anchor["asset_id"])
            ):
                return None
            question += original["question"] + "\n"
    elif choice.trigger(run.text) != row.reason or message.data.get("activity_ids"):
        return None
    if not source or not source.get("course_id"):
        return None
    scope = next(attempt_evidence.visible_sources(db, row.owner, [source]))
    if not scope or scope["course_id"] != source["course_id"]:
        return None
    muted = (db.scalar(select(preferences.c.settings).where(preferences.c.owner == row.owner)) or {}).get(
        "muted_study_courses", {}
    )
    if source["course_id"] in muted:
        return None
    page = ""
    if source.get("asset_id"):
        source.setdefault("page", 1)
        source.setdefault("file_revision", source["asset_id"])
        page = db.scalar(
            select(pages.c.body).where(pages.c.asset_id == source["asset_id"], pages.c.page == source["page"])
        )
        if page is None:
            return None
        source["name"] = scope.get("asset_name")
    key = digest([origin, attempt_evidence.location(source), page, run.text, question, dependencies])
    if row.context_key and row.context_key != key:
        return None
    if reference := row.plan.get("support"):
        verified = attempt_evidence.evidence_for(db, row.owner, key=reference[0])
        if not verified or verified[0]["fingerprint"] != reference[1]:
            return None
    return dict(request=run.text, task=question, page=page or "", key=key, source=source, url=origin)


def refused(db, owner, course, template):
    return bool(
        db.scalar(
            select(offers.c.id)
            .where(
                offers.c.owner == owner,
                offers.c.course_id == course,
                offers.c.template == template,
                offers.c.state == "dismissed",
            )
            .limit(1)
        )
    )


def derive(db, row, now):
    info = current(db, row, now, publish=True)
    if not info:
        return None
    prior = attempt_evidence.evidence_for(db, row.owner, at_ms=row.created)
    decision = choice.select_template(info["request"], info["task"], info["page"], prior, row.reason)
    if not decision or refused(db, row.owner, info["source"]["course_id"], decision["template"]):
        return None
    return info, decision


def claim(key):
    now = now_ms()
    with sessions.begin() as db:
        query = select(offers).where(
            or_(offers.c.state == "pending", (offers.c.state == "running") & (offers.c.lease_until <= now))
        )
        if key:
            query = query.where(offers.c.id == key)
        item = (
            db.execute(query.order_by(offers.c.created).limit(1).with_for_update(skip_locked=True))
            .mappings()
            .first()
        )
        if not item:
            return None
        lease = str(uuid4())
        db.execute(
            update(offers)
            .where(offers.c.id == item.id)
            .values(state="running", lease=lease, lease_until=now + 120000)
        )
        return item, lease


def publish(db, item, lease, values=None):
    lock_owner(db, item.owner)
    row = (
        db.execute(
            select(offers)
            .where(offers.c.id == item.id, offers.c.state == "running", offers.c.lease == lease)
            .with_for_update()
        )
        .mappings()
        .first()
    )
    if not row:
        return
    now = now_ms()
    fields = dict(lease=None, lease_until=None, state="skipped")
    latest = derive(db, row, now) if values else None
    if latest and latest[0]["key"] == values[0] and latest[1] == values[1]:
        info, picked = latest
        plan = values[2]
        fields.update(
            state="offered",
            offered_at=now,
            expires=now + DAY,
            template=picked["template"],
            context_key=info["key"],
            course_id=info["source"]["course_id"],
            plan=plan,
        )
    db.execute(update(offers).where(offers.c.id == row.id).values(**fields))


def run_once(key=None):
    """Do not hold a DB lease on a connection or a user lock during generation."""
    job = claim(key)
    if not job:
        return False
    item, lease = job
    try:
        with sessions() as db:
            candidate = derive(db, item, now_ms())
        values = None
        if candidate:
            info, picked = candidate
            plan = choice.prepare(picked, info["url"], item.owner)
            if plan:
                values = (info["key"], picked, plan)
        with sessions.begin() as db:
            publish(db, item, lease, values)
    except Exception as exc:
        log.warning("optional experiment unavailable type=%s", type(exc).__name__)
        with sessions.begin() as db:
            publish(db, item, lease)
    return True


async def worker():
    while True:
        try:
            if await asyncio.to_thread(run_once):
                continue
        except Exception as exc:
            log.warning("opportunity scan failed type=%s", type(exc).__name__)
        await asyncio.sleep(0.8)
