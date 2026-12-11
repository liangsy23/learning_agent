"""Execution storage; account checks and commits do not depend on a browser."""
import hashlib
import json
import time
from uuid import NAMESPACE_URL, uuid4, uuid5

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from .agent_schema import ACTIVE_STATES, commands, conversations, events, messages, native_sessions, runs
from .db import Binding, sessions
from .agent_native import public_products, verified_grade_event
from .reply_style import clean_scroll_headline


def now_ms():
    return time.time_ns() // 1_000_000


def owned_conversation(db, owner, key, lock=False):
    query = select(conversations).where(conversations.c.id == str(key), conversations.c.owner == owner)
    row = db.execute(query.with_for_update() if lock else query).mappings().first()
    if not row:
        raise HTTPException(404, "对话不存在")
    return row


def owned_run(db, owner, key, lock=False):
    query = select(runs).where(runs.c.id == str(key), runs.c.owner == owner)
    row = db.execute(query.with_for_update() if lock else query).mappings().first()
    if not row:
        raise HTTPException(404, "任务不存在")
    return row


def run_view(row):
    view = {k: row[k] for k in ("id", "conversation_id", "engine", "capability", "state", "created", "updated", "answer", "waiting", "error")}
    view["answer"] = clean_scroll_headline(view["answer"])
    return view


def conversation_view(db, owner, key, limit=None, before=None, at=None):
    row = owned_conversation(db, owner, key)
    query = select(messages).where(messages.c.conversation_id == row.id)
    if before is not None:
        query = query.where(messages.c.ordinal < before)
    if at is not None:
        query = query.where(messages.c.ordinal >= at)
    if limit is None:
        items = list(db.execute(query.order_by(messages.c.ordinal)).mappings())
        older = False
    else:
        order = messages.c.ordinal if at is not None else messages.c.ordinal.desc()
        page = list(db.execute(query.order_by(order).limit(limit + 1)).mappings())
        older = len(page) > limit if at is None else bool(db.scalar(select(messages.c.id).where(
            messages.c.conversation_id == row.id, messages.c.ordinal < at).limit(1)))
        items = sorted(page[:limit], key=lambda message: message.ordinal)
    active = db.execute(select(runs).where(runs.c.conversation_id == row.id, runs.c.state.in_(ACTIVE_STATES))).mappings().first()
    projected = []
    submissions = {}
    hidden = None
    for message in items:
        value = {k: message[k] for k in ("id", "role", "text", "data", "created", "run_id", "ordinal")}
        if value["data"].get("files"):
            from .agent_files import hidden_snapshot_ids, visible_files
            if hidden is None:
                hidden = hidden_snapshot_ids(db, owner)
            value["data"] = visible_files(value["data"], hidden)
        if value["role"] == "assistant":
            value["text"] = clean_scroll_headline(value["text"])
        if value["role"] == "user" and value["run_id"] and value["data"].get("mastery_answer"):
            submissions[value["run_id"]] = value["data"]["mastery_answer"]
        if value["data"].get("products"):
            value["data"] = {**value["data"], "products": public_products(
                [{"metadata": p} for p in value["data"]["products"]], submissions.get(value["run_id"]))}
        projected.append(value)
    return dict(row) | {"messages": projected,
                        "active_run": run_view(active) if active else None,
                        "before": items[0].ordinal if older and items else None}


def create_conversation(db, owner, key, title):
    old = db.execute(select(conversations).where(conversations.c.id == str(key))).mappings().first()
    if old:
        return owned_conversation(db, owner, key)
    stamp = now_ms()
    db.execute(insert(conversations).values(id=str(key), owner=owner, title=title, created=stamp, updated=stamp, archived=False).on_conflict_do_nothing())
    return owned_conversation(db, owner, key)


def add_event(db, key, kind, data, native_seq=None):
    query = insert(events).values(run_id=key, kind=kind, data=data, created=now_ms(), native_seq=native_seq)
    if native_seq is not None:
        query = query.on_conflict_do_nothing(index_elements=[events.c.run_id, events.c.native_seq])
    return db.scalar(query.returning(events.c.id))


def append_message(db, conversation, key, role, text, data=None, run=None, native_ref=None, native_message=None):
    query = insert(messages).values(id=str(key), conversation_id=conversation, run_id=run, role=role, text=text,
        data=data or {}, created=now_ms(), native_ref=native_ref, native_message=native_message).on_conflict_do_nothing()
    return db.scalar(query.returning(messages.c.id))


def fingerprint_for(conversation, data):
    return hashlib.sha256(json.dumps([str(conversation), data], ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def enqueue(db, owner, conversation, key, text, engine, capability, payload, fingerprint=None):
    item = owned_conversation(db, owner, conversation, lock=True)
    if item.archived:
        raise HTTPException(409, "请先恢复这段对话")
    binding = db.get(Binding, owner)
    if not binding:
        raise HTTPException(503, "当前账号尚未绑定阿蓝")
    fingerprint = fingerprint or fingerprint_for(conversation, [text, engine, capability, payload])
    prior = db.execute(select(runs).where(runs.c.id == str(key))).mappings().first()
    if prior:
        prior = owned_run(db, owner, key)
        if prior.fingerprint != fingerprint:
            raise HTTPException(409, "该提交标识已用于另一条请求")
        return prior, False
    if db.scalar(select(runs.c.id).where(runs.c.conversation_id == str(conversation), runs.c.state.in_(ACTIVE_STATES))):
        raise HTTPException(409, "这段对话还有正在处理的事项，请继续或结束后再发送")
    origin = getattr(binding, engine)
    ref = db.execute(select(native_sessions).where(native_sessions.c.conversation_id == str(conversation),
        native_sessions.c.engine == engine, native_sessions.c.origin == origin)).mappings().first()
    if not ref:
        ref_key = str(uuid4())
        db.execute(native_sessions.insert().values(id=ref_key, conversation_id=str(conversation), engine=engine, origin=origin,
            session_id="alan-" + str(conversation) if engine == "qwenpaw" else None, chat_id=None,
            user_id=owner if engine == "qwenpaw" else "local", agent_id="default", synced_order=0))
    else:
        ref_key = ref.id
    stamp = now_ms()
    db.execute(runs.insert().values(id=str(key), owner=owner, conversation_id=str(conversation), engine=engine,
        capability=capability, text=text, payload=payload, fingerprint=fingerprint, state="queued", created=stamp, updated=stamp,
        native_ref=ref_key, native_turn=None, native_seq=0, dispatched=False, attempts=0, answer="", waiting=None, error="",
        cancel_requested=False, lease=None, lease_until=0))
    context = {k: payload[k] for k in ("source", "note_id", "knowledge_ids", "knowledge_titles") if payload.get(k)}
    user_data = {"context": context} if context else {}
    if payload.get("attachments"):
        user_data["files"] = payload["attachments"]
    for name in ("mastery_answer", "mastery_skip"):
        if payload.get(name):
            user_data[name] = payload[name]
    append_message(db, str(conversation), uuid5(NAMESPACE_URL, str(key) + ":user"), "user", text, user_data, run=str(key))
    add_event(db, str(key), "queued", {})
    changed = {"updated": stamp}
    if item.title == "新对话":
        changed["title"] = " ".join(text.split())[:48]
    db.execute(update(conversations).where(conversations.c.id == str(conversation)).values(**changed))
    return owned_run(db, owner, key), True


class LeaseLost(RuntimeError):
    pass


def claim():
    stamp = now_ms()
    with sessions.begin() as db:
        pending = select(commands.c.run_id).where(commands.c.state == "pending")
        row = db.execute(select(runs).where(runs.c.lease_until < stamp,
            (runs.c.state.in_(("queued", "running", "recovering", "cancelling"))) |
            ((runs.c.state == "waiting_input") & runs.c.id.in_(pending)))
            .order_by(runs.c.created).with_for_update(skip_locked=True).limit(1)).mappings().first()
        if not row:
            return None
        lease = str(uuid4())
        db.execute(update(runs).where(runs.c.id == row.id).values(lease=lease, lease_until=stamp + 60_000,
            state="recovering" if row.dispatched else "running", attempts=row.attempts + 1, updated=stamp))
        return row.id, lease


def load_execution(key, lease):
    with sessions.begin() as db:
        row = db.execute(select(runs).where(runs.c.id == key, runs.c.lease == lease)).mappings().first()
        if not row:
            raise LeaseLost()
        ref = db.execute(select(native_sessions).where(native_sessions.c.id == row.native_ref)).mappings().one()
        return dict(row), dict(ref)


def persist(key, lease_token, kind=None, data=None, native_seq=None, **values):
    with sessions.begin() as db:
        row = db.execute(select(runs).where(runs.c.id == key, runs.c.lease == lease_token).with_for_update()).mappings().first()
        if not row:
            raise LeaseLost()
        if native_seq is not None and native_seq <= row.native_seq:
            return
        if kind:
            event_data = verified_grade_event(data, row.payload.get("mastery_answer")) if kind in ("product", "tool", "result") else data
            add_event(db, key, kind, event_data or {}, native_seq)
        if kind == "waiting" and data.get("text"):
            identity = str(native_seq) if native_seq is not None else hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
            append_message(db, row.conversation_id, uuid5(NAMESPACE_URL, key + ":question:" + identity), "assistant", data["text"],
                {"kind": "question", "questions": data.get("questions", [])}, run=key)
        if native_seq is not None:
            values["native_seq"] = native_seq
        changes = {"updated": now_ms(), "lease_until": now_ms() + 60_000, **values}
        db.execute(update(runs).where(runs.c.id == key, runs.c.lease == lease_token).values(**changes))


def finish(key, lease, state, answer="", error=""):
    with sessions.begin() as db:
        row = db.execute(select(runs).where(runs.c.id == key, runs.c.lease == lease).with_for_update()).mappings().first()
        if not row:
            raise LeaseLost()
        if row.payload.get("check_transfer") and row.cancel_requested:
            state, answer, error = "cancelled", "", ""
        outputs = db.execute(select(events).where(events.c.run_id == key, events.c.kind.in_(("result", "product", "tool", "files"))).order_by(events.c.id)).mappings().all()
        products = public_products([{"data": event.data} for event in outputs], row.payload.get("mastery_answer"))
        data = {"engine": row.engine, "capability": row.capability}
        if state == "completed" and answer and row.payload.get("check_transfer"):
            data["transfer_reviewed"] = True
        captured = {file["id"]: file for event in outputs if event.kind == "files" for file in event.data.get("files", [])}
        if captured:
            data["files"] = list(captured.values())
        if state == "completed" and row.payload.get("mastery_skip"):
            data["completed_skip"] = row.payload["mastery_skip"]
        if products:
            data["products"] = products
        # Reuse the existing note/annotation receipt parser for actual learning
        # tool results. It does not infer success from assistant prose.
        from .assistant_api import extract_turn_artifacts
        receipts = []
        for event in outputs:
            if event.kind == "tool" and event.data.get("output"):
                _, found = extract_turn_artifacts({"content": [{"data": event.data}]})
                receipts.extend(found)
        if receipts:
            data["receipts"] = receipts
        if answer or products or receipts:
            append_message(db, row.conversation_id, uuid5(NAMESPACE_URL, key + ":assistant"), "assistant", answer,
                           data, run=key)
        # DeepTutor persists the grade before generating tutor prose. A later
        # interruption must not undo that committed learner action.
        if products and row.payload.get("mastery_answer"):
            from .followup_evidence import record_grade
            record_grade(db, row, products)
        db.execute(update(runs).where(runs.c.id == key).values(state=state, answer=answer, error=error,
            waiting=None, updated=now_ms(), lease=None, lease_until=0))
        db.execute(update(conversations).where(conversations.c.id == row.conversation_id).values(updated=now_ms()))
        local_assessment_reply = row.payload.get("assessment_rule") and not row.dispatched
        if state == "completed" and row.native_ref and row.capability != "schedule" and not local_assessment_reply:
            latest = db.scalar(select(messages.c.ordinal).where(messages.c.conversation_id == row.conversation_id).order_by(messages.c.ordinal.desc()).limit(1)) or 0
            db.execute(update(native_sessions).where(native_sessions.c.id == row.native_ref).values(synced_order=latest))
        if state == "cancelled":
            db.execute(update(commands).where(commands.c.run_id == key, commands.c.kind == "cancel", commands.c.state == "pending").values(state="accepted"))
        db.execute(update(commands).where(commands.c.run_id == key, commands.c.state == "pending").values(state="not_needed"))
        add_event(db, key, "terminal", {"state": state, "answer": answer, "error": error})


def update_reference(key, lease, **values):
    with sessions.begin() as db:
        row = db.execute(select(runs).where(runs.c.id == key, runs.c.lease == lease).with_for_update()).mappings().first()
        if not row:
            raise LeaseLost()
        db.execute(update(native_sessions).where(native_sessions.c.id == row.native_ref).values(**values))


def pending_commands(key):
    with sessions() as db:
        return [dict(c) for c in db.execute(select(commands).where(commands.c.run_id == key,
            commands.c.state == "pending").order_by(commands.c.created)).mappings()]


def acknowledge(key, lease, command, accepted):
    with sessions.begin() as db:
        row = db.execute(select(runs).where(runs.c.id == key, runs.c.lease == lease).with_for_update()).mappings().first()
        if not row:
            raise LeaseLost()
        target = db.execute(select(commands).where(commands.c.id == command, commands.c.run_id == key)).mappings().first()
        if not target or target.state != "pending":
            return
        db.execute(update(commands).where(commands.c.id == command).values(state="accepted" if accepted else "rejected"))
        add_event(db, key, "command_ack", {"id": command, "accepted": accepted, "kind": target.kind})
        if accepted and target.kind == "reply":
            db.execute(update(runs).where(runs.c.id == key).values(state="running", waiting=None, updated=now_ms()))
