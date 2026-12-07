"""Account-owned conversations and durable native runs, shared by both clients."""
import asyncio
import json
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select, update

from .agent_schema import ACTIVE_STATES, TERMINAL_STATES, commands, conversations, events, messages, runs
from .agent_store import (add_event, append_message, conversation_view, create_conversation,
    enqueue, fingerprint_for, now_ms, owned_conversation, owned_run, run_view)
from .auth import Db, Principal
from .db import sessions
from .workspace import Source, asset_for
from .classroom_schema import courses, recordings
from .workspace_schema import notes

router = APIRouter(prefix="/api/agent", tags=["agent"])
Engine = Literal["qwenpaw", "deeptutor"]
Capability = Literal["chat", "deep_solve", "mastery_path", "ask_questions", "deep_question", "deep_research", "visualize", "immersive_reading"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConversationInput(Input):
    id: UUID = Field(default_factory=uuid4)
    title: str = Field(default="新对话", min_length=1, max_length=200)


class ConversationEdit(Input):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    archived: bool | None = None


class MasteryAnswer(Input):
    question_id: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=8000)
    answers: dict[str, str] | None = Field(default=None, min_length=1, max_length=4)

    @field_validator("answers")
    @classmethod
    def bounded_answers(cls, value):
        if value and any(not k.strip() or len(k) > 200 or not v.strip() or len(v) > 8000 for k, v in value.items()):
            raise ValueError("请填写完整且有效的作答")
        return value


class MasterySkip(Input):
    question_id: str = Field(min_length=1, max_length=200)


class TurnInput(Input):
    id: UUID
    text: str = Field(min_length=1, max_length=16000)
    engine: Engine = "qwenpaw"
    capability: Capability = "chat"
    source: Source | None = None
    note_id: UUID | None = None
    material_scope: Literal["page", "material"] = "page"
    config: dict = Field(default_factory=dict)
    knowledge_bases: list[str] = Field(default_factory=list, max_length=50)
    knowledge_ids: list[UUID] = Field(default_factory=list, max_length=20)
    mastery_answer: MasteryAnswer | None = None
    mastery_skip: MasterySkip | None = None
    research_from: UUID | None = None

    @field_validator("text")
    @classmethod
    def nonempty(cls, value):
        if not value.strip():
            raise ValueError("请输入内容")
        return value.strip()


class CommandInput(Input):
    id: UUID
    text: str = Field(default="", max_length=16000)
    answers: list[dict[str, str]] = Field(default_factory=list, max_length=20)


@router.get("/conversations")
def list_conversations(user: Principal, db: Db, archived: bool = False, before: int | None = None,
                       limit: int = Query(default=100, ge=1, le=200)):
    query = select(conversations).where(conversations.c.owner == user.id, conversations.c.archived == archived)
    if before is not None:
        query = query.where(conversations.c.updated < before)
    return [dict(r) for r in db.execute(query.order_by(conversations.c.updated.desc(), conversations.c.id).limit(limit)).mappings()]


@router.post("/conversations")
def new_conversation(body: ConversationInput, user: Principal, db: Db):
    result = dict(create_conversation(db, user.id, body.id, body.title))
    db.commit()
    return result


@router.get("/conversations/{key}")
def get_conversation(key: UUID, user: Principal, db: Db):
    return conversation_view(db, user.id, key)


@router.patch("/conversations/{key}")
def edit_conversation(key: UUID, body: ConversationEdit, user: Principal, db: Db):
    owned_conversation(db, user.id, key, lock=True)
    values = body.model_dump(exclude_none=True)
    if values.get("archived") and db.scalar(select(runs.c.id).where(runs.c.conversation_id == str(key), runs.c.state.in_(ACTIVE_STATES))):
        raise HTTPException(409, "请先结束正在处理的事项")
    if values:
        db.execute(update(conversations).where(conversations.c.id == str(key)).values(**values, updated=now_ms()))
    db.commit()
    return dict(owned_conversation(db, user.id, key))


@router.post("/conversations/{key}/turns", status_code=202)
def send_turn(key: UUID, body: TurnInput, user: Principal, db: Db):
    owned_conversation(db, user.id, key, lock=True)
    fingerprint = fingerprint_for(key, body.model_dump(mode="json", exclude={"id"}))
    if db.scalar(select(runs.c.id).where(runs.c.id == str(body.id))):
        prior = owned_run(db, user.id, body.id)
        if prior.fingerprint != fingerprint:
            raise HTTPException(409, "该提交标识已用于另一条请求")
        return run_view(prior)
    if body.engine == "qwenpaw" and body.capability != "chat":
        raise HTTPException(422, "请选择对应的学习能力")
    if body.knowledge_bases:
        raise HTTPException(422, "请使用本人资料建立的知识库；原生知识库映射尚未开放")
    from .agent_knowledge import selected_collections
    collections = selected_collections(db, user.id, [str(k) for k in body.knowledge_ids])
    defaults = {"mode": "report", "depth": "standard"} if body.capability == "deep_research" else {"render_mode": "html"} if body.capability == "visualize" else {}
    config = {**defaults, **body.config}
    payload = {"config": config, "knowledge_bases": [r.native_id or r.native_name for r in collections],
               "knowledge_ids": [r.id for r in collections], "knowledge_titles": [r.title for r in collections], "language": "zh"}
    if body.capability == "deep_research":
        payload["tools"] = ["web_search", "web_fetch"]
    if body.research_from:
        if body.engine != "deeptutor" or body.capability != "deep_research" or not config.get("confirmed_outline"):
            raise HTTPException(422, "请确认这次研究的范围")
        source = db.execute(select(messages).where(messages.c.id == str(body.research_from), messages.c.conversation_id == str(key))).mappings().first()
        outline = next((p["research_outline"] for p in (source.data.get("products", []) if source else []) if p.get("research_outline")), None)
        if not outline:
            raise HTTPException(404, "研究提纲不存在")
        payload.update(research_topic=outline["topic"], research_from=str(body.research_from))
    if body.mastery_answer or body.mastery_skip:
        if body.engine != "deeptutor" or body.capability != "mastery_path" or (body.mastery_answer and body.mastery_skip):
            raise HTTPException(422, "请通过对应题卡作答或跳过")
        from .agent_native import pending_mastery_cards
        rows = db.execute(select(messages.c.data).where(messages.c.conversation_id == str(key)).order_by(messages.c.ordinal)).scalars().all()
        card = body.mastery_answer or body.mastery_skip
        available = pending_mastery_cards(rows)
        if card.question_id not in available:
            raise HTTPException(409, "这道题不属于当前对话，或已经完成，请刷新后再试")
        if body.mastery_answer and body.mastery_answer.answers:
            children = {q["question_id"] for q in available[card.question_id].get("questions", [])}
            if not set(body.mastery_answer.answers).issubset(children):
                raise HTTPException(422, "作答包含其他题目的标识")
        payload["mastery_answer" if body.mastery_answer else "mastery_skip"] = card.model_dump(exclude_none=True)
    if body.note_id:
        if not db.scalar(select(notes.c.id).where(notes.c.id == str(body.note_id), notes.c.owner == user.id)):
            raise HTTPException(404, "笔记不存在")
        payload["note_id"] = str(body.note_id)
    if body.source:
        # Authorize local IDs now; expensive import/reading happens in the
        # durable worker, so acknowledgement never waits for the model.
        source = body.source
        if source.asset_id:
            asset_for(db, user.id, source.asset_id)
        for key_value, table, label in ((source.course_id, courses, "课程"), (source.recording_id, recordings, "课堂记录")):
            if key_value and not db.scalar(select(table.c.id).where(table.c.id == str(key_value), table.c.owner == user.id)):
                raise HTTPException(404, label + "不存在")
        payload.update(source=source.model_dump(mode="json"), material_scope=body.material_scope)
    row, _ = enqueue(db, user.id, key, body.id, body.text, body.engine, body.capability, payload, fingerprint)
    result = run_view(row)
    db.commit()
    return result


@router.get("/runs")
def list_runs(user: Principal, db: Db, limit: int = Query(default=100, ge=1, le=200)):
    return [run_view(r) for r in db.execute(select(runs).where(runs.c.owner == user.id)
        .order_by(runs.c.created.desc()).limit(limit)).mappings()]


@router.get("/runs/{key}")
def get_run(key: UUID, user: Principal, db: Db):
    return run_view(owned_run(db, user.id, key))


def enqueue_command(db, owner, key, body, kind):
    row = owned_run(db, owner, key, lock=True)
    data = {"text": body.text, "answers": body.answers} if kind == "reply" else {}
    old = db.execute(select(commands).where(commands.c.id == str(body.id))).mappings().first()
    if old:
        if old.run_id != str(key) or old.kind != kind or old.data != data:
            raise HTTPException(409, "该操作标识已用于另一条请求")
        return {"id": old.id, "state": old.state}
    if row.state in TERMINAL_STATES:
        if kind == "cancel":
            return {"id": str(body.id), "state": row.state}
        raise HTTPException(409, "这项任务已结束")
    if kind == "reply":
        if row.engine != "deeptutor" or row.state != "waiting_input":
            raise HTTPException(409, "当前任务没有等待这项回复")
        if not body.text.strip() and not body.answers:
            raise HTTPException(422, "请填写回复")
        if db.scalar(select(commands.c.id).where(commands.c.run_id == str(key), commands.c.kind == "reply", commands.c.state == "pending")):
            raise HTTPException(409, "你的回复正在提交")
        append_message(db, row.conversation_id, body.id, "user", body.text or json.dumps(body.answers, ensure_ascii=False),
                       {"reply_to": str(key)}, run=str(key))
    else:
        db.execute(update(runs).where(runs.c.id == str(key)).values(cancel_requested=True, state="cancelling", updated=now_ms()))
    db.execute(commands.insert().values(id=str(body.id), run_id=str(key), kind=kind, data=data, state="pending", created=now_ms()))
    add_event(db, str(key), "command", {"id": str(body.id), "kind": kind, "state": "pending"})
    return {"id": str(body.id), "state": "pending"}


@router.post("/runs/{key}/cancel", status_code=202)
def cancel_run(key: UUID, body: CommandInput, user: Principal, db: Db):
    result = enqueue_command(db, user.id, key, body, "cancel")
    db.commit()
    return result


@router.post("/runs/{key}/reply", status_code=202)
def reply_to_run(key: UUID, body: CommandInput, user: Principal, db: Db):
    result = enqueue_command(db, user.id, key, body, "reply")
    db.commit()
    return result


@router.get("/runs/{key}/events")
async def watch_run(key: UUID, request: Request, user: Principal, db: Db, after: int = Query(default=0, ge=0), follow: bool = False):
    owned_run(db, user.id, key)
    db.commit()
    owner = user.id

    async def stream():
        cursor = after
        heartbeat = 0
        snapshot = None
        while not await request.is_disconnected():
            with sessions() as current:
                row = owned_run(current, owner, key)
                batch = current.execute(select(events).where(events.c.run_id == str(key), events.c.id > cursor)
                    .order_by(events.c.id).limit(200)).mappings().all()
                view = run_view(row)
            for event in batch:
                cursor = event.id
                yield json.dumps({"id": cursor, "event": event.kind, "data": event.data}, ensure_ascii=False) + "\n"
            if len(batch) == 200:
                continue
            if not follow or view["state"] in TERMINAL_STATES:
                yield json.dumps({"event": "snapshot", "data": view}, ensure_ascii=False) + "\n"
                return
            if view["state"] == "waiting_input" and snapshot != (view["state"], view["updated"]):
                snapshot = (view["state"], view["updated"])
                yield json.dumps({"event": "snapshot", "data": view}, ensure_ascii=False) + "\n"
                if not follow:
                    return
            heartbeat += 1
            if heartbeat % 50 == 0:
                yield json.dumps({"event": "heartbeat", "id": cursor}) + "\n"
            await asyncio.sleep(.2)

    return StreamingResponse(stream(), media_type="application/x-ndjson", headers={"X-Accel-Buffering": "no"})
