"""Resume a requested read as its pages become available, without another chat turn."""
import time

from sqlalchemy import delete, select, update

from .agent_schema import conversations, messages, runs
from .db import sessions
from .learning_intent import enabled
from .library_schema import waits
from .study_pages import locate
from .study_progress import restricted


def register(db, run, course):
    db.execute(waits.insert().values(run_id=run.id, course_id=course, after=int(time.time())))


def refresh():
    """One short transaction. Reading a page never runs a model, schedules
    a reminder, changes message order or appends an unsolicited new reply.
    """
    now = int(time.time())
    with sessions.begin() as db:
        item = db.execute(select(waits).where(waits.c.after <= now)
            .order_by(waits.c.after, waits.c.run_id).limit(1)
            .with_for_update(skip_locked=True)).first()
        if not item:
            return False
        key = item.run_id
        run = db.execute(select(runs).join(conversations, conversations.c.id == runs.c.conversation_id)
            .where(runs.c.id == key, runs.c.state == "completed", ~runs.c.cancel_requested,
                   conversations.c.owner == runs.c.owner, ~conversations.c.archived)).mappings().first()
        cursor = waits.c.run_id == key
        if (not run or not enabled("STUDY_AUTO") or run.payload.get("assessment_rule")
                or (run.payload.get("study_action") or {}).get("kind") != "locate"):
            db.execute(delete(waits).where(cursor))
            return True
        if restricted(db, run.owner, now):
            db.execute(update(waits).where(cursor).values(after=now+60))
            return True
        message = db.execute(select(messages).where(messages.c.run_id == key,
            messages.c.conversation_id == run.conversation_id, messages.c.role == "assistant",
            messages.c.data["page_wait"].as_string() == item.course_id).with_for_update()).mappings().first()
        if not message:
            db.execute(delete(waits).where(cursor))
            return True
        # Pin the original catalog choice even if a new term has started.
        answer, extra = locate(db, run, pin=item.course_id)
        if extra.get("page_wait"):
            db.execute(update(waits).where(cursor).values(after=now+10))
        else:
            db.execute(delete(waits).where(cursor))
        if answer != message.text or not extra.get("page_wait"):
            data = {k: v for k,v in message.data.items() if k != "page_wait"}
            db.execute(update(messages).where(messages.c.id == message.id)
                       .values(text=answer, data={**data, **extra}))
            db.execute(update(runs).where(runs.c.id == key).values(answer=answer))
        return True
