"""Import public native history and adopt execution, preserving native identity."""
from urllib.parse import quote
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

import httpx
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update

from .agent_native import native_messages
from .agent_schema import ACTIVE_STATES, conversations, messages, native_sessions, runs
from .agent_store import add_event, append_message, conversation_view, create_conversation, fingerprint_for, now_ms
from .auth import Db, Principal
from .db import User
from .assistant_api import CONTEXT_PREFIX
from .reply_style import clean_reply
from .workspace import binding
from .agent_import_schema import grants

router = APIRouter(prefix="/api/agent/native", tags=["agent"])


def native_sources(db, owner, engine):
    current = getattr(binding(db, owner), engine)
    origins = [current] + list(db.execute(select(grants.c.origin).where(grants.c.owner == owner, grants.c.engine == engine).distinct()).scalars())
    return [{"id": str(uuid5(NAMESPACE_URL, "alan-native-source:" + engine + ":" + origin)), "engine": engine,
             "title": "当前服务" if origin == current else "已连接的原程序", "origin": origin} for origin in dict.fromkeys(origins)]


def native_origin(db, owner, engine, source_id=None):
    sources = native_sources(db, owner, engine)
    source = next((s for s in sources if not source_id or s["id"] == str(source_id)), None)
    if not source:
        raise HTTPException(404, "原程序来源不存在或尚未授权")
    return source["origin"]


def execution_origin_allowed(db, owner, ref):
    bound = binding(db, owner)
    return getattr(bound, ref["engine"]) == ref["origin"] or bool(db.scalar(select(grants.c.owner).where(
        grants.c.owner == owner, grants.c.engine == ref["engine"], grants.c.origin == ref["origin"],
        grants.c.agent_id == ref["agent_id"], grants.c.source_user == ref["user_id"])))


def source_allowed(db, owner, engine, origin, agent, source_user, session):
    # Private generation and scoring are never importable as learner chats.
    if engine == "qwenpaw" and str(session or "").startswith(("alan-internal-", "assessment-scope-", "classroom-step-", "study-")):
        return False
    if engine == "deeptutor":
        from .workspace_schema import study_generations
        if db.scalar(select(study_generations.c.run_id).where(
                study_generations.c.origin == origin, study_generations.c.native_session == session)):
            return False
    # Shared native single-user runtimes do not make all histories public.
    owned = db.scalar(select(native_sessions.c.id).join(conversations,
        native_sessions.c.conversation_id == conversations.c.id).where(conversations.c.owner == owner,
        native_sessions.c.engine == engine, native_sessions.c.origin == origin,
        native_sessions.c.agent_id == agent, native_sessions.c.user_id == source_user,
        native_sessions.c.session_id == session))
    if owned or (engine == "qwenpaw" and source_user == owner and session == "learning-" + owner and agent == "default"):
        return True
    return bool(db.scalar(select(grants.c.owner).where(grants.c.owner == owner, grants.c.engine == engine,
        grants.c.origin == origin, grants.c.agent_id == agent, grants.c.source_user == source_user)))


class NativeImport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID = Field(default_factory=uuid4)
    engine: str = Field(pattern=r"^(qwenpaw|deeptutor)$")
    native_id: str = Field(min_length=1, max_length=240)
    agent_id: str = Field(default="default", pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,120}$")
    source_id: UUID | None = None


@router.get("/sources")
def list_native_sources(user: Principal, db: Db, engine: str = Query(pattern=r"^(qwenpaw|deeptutor)$")):
    return [{k: v for k, v in source.items() if k != "origin"} for source in native_sources(db, user.id, engine)]


def import_title(title, engine):
    cleaned = " ".join(str(title or "").split())
    if cleaned.startswith(("你正在阿蓝", "你在阿蓝", "[当前伴学上下文")):
        return "原程序对话"
    return cleaned[:200] or "未命名对话"


@router.get("/sessions")
async def native_session_list(user: Principal, db: Db, engine: str = Query(pattern=r"^(qwenpaw|deeptutor)$"),
                              agent_id: str = Query(default="default", pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,120}$"), offset: int = Query(default=0, ge=0), source_id: UUID | None = None):
    origin = native_origin(db, user.id, engine, source_id)
    async with httpx.AsyncClient(base_url=origin, trust_env=False, timeout=30, headers={"X-Agent-Id": agent_id}) as client:
        response = await client.get("/api/chats" if engine == "qwenpaw" else "/api/sessions", params={"offset": offset, "limit": 100} if engine == "deeptutor" else {})
        response.raise_for_status()
        rows = response.json() if engine == "qwenpaw" else response.json().get("sessions", [])
    return [{"id": r["id"], "engine": engine, "title": import_title(r.get("name") or r.get("title"), engine),
             "state": r.get("status", ""), "updated": r.get("updated_at"), "source_user": r.get("user_id", "local")}
            for r in rows if source_allowed(db, user.id, engine, origin, agent_id, r.get("user_id", "local"), r.get("session_id", r["id"]))]


def active_native_turn(detail):
    turns = detail.get("active_turns") or []
    if isinstance(turns, dict):
        turns = list(turns.values())
    candidates = [t for t in turns if t.get("status") in ("queued", "running", "recovering", "waiting_input")]
    return next((t for t in candidates if t.get("id") == detail.get("active_turn_id")), candidates[-1] if candidates else None)


@router.post("/import")
async def import_native(body: NativeImport, user: Principal, db: Db):
    origin = native_origin(db, user.id, body.engine, body.source_id)
    async with httpx.AsyncClient(base_url=origin, trust_env=False, timeout=30, headers={"X-Agent-Id": body.agent_id}) as client:
        if body.engine == "qwenpaw":
            response = await client.get("/api/chats")
            response.raise_for_status()
            chat = next((r for r in response.json() if r["id"] == body.native_id), None)
            if not chat:
                raise HTTPException(404, "原生对话不存在")
            source_session, source_user = chat["session_id"], chat["user_id"]
            if not source_allowed(db, user.id, body.engine, origin, body.agent_id, source_user, source_session):
                raise HTTPException(404, "原生对话不存在或尚未授权导入")
            response = await client.get("/api/chats/" + quote(body.native_id, safe=""))
            title = chat.get("name", "原生对话")
        else:
            source_session, source_user = body.native_id, "local"
            if not source_allowed(db, user.id, body.engine, origin, body.agent_id, source_user, source_session):
                raise HTTPException(404, "原生对话不存在或尚未授权导入")
            response = await client.get("/api/sessions/" + quote(body.native_id, safe=""))
            title = "原生学习对话"
        if response.status_code == 404:
            raise HTTPException(404, "原生对话不存在")
        response.raise_for_status()
        detail = response.json()
        title = detail.get("title") or title
    if body.engine == "deeptutor":
        # Covers an import racing the very first native acknowledgement.
        from .workspace_schema import study_generations
        ids = [str((m.get("metadata") or {}).get("client_submission_id"))
               for m in detail.get("messages", []) if m.get("role") == "user"]
        if ids and db.scalar(select(study_generations.c.run_id).where(
                study_generations.c.origin == origin, study_generations.c.run_id.in_(ids))):
            raise HTTPException(404, "练习请从原对话继续")
    projected = native_messages(body.engine, detail)
    captured = []
    if body.engine == "qwenpaw" and detail.get("status") != "running":
        from .agent_files import capture_files
        from .agent_native import QwenPaw
        adapter = QwenPaw({"origin": origin, "agent_id": body.agent_id, "user_id": source_user, "session_id": source_session})
        try:
            captured = await capture_files(adapter, user.id, detail)
        finally:
            await adapter.close()
    last_assistant = next((m["native_id"] for m in reversed(projected) if m["role"] == "assistant"), None)
    if body.engine == "qwenpaw" and source_session == "learning-" + user.id:
        for message in projected:
            if message["role"] == "user":
                message["text"] = CONTEXT_PREFIX.sub("", message["text"])
    # Serialize identity adoption across tabs after the read-only upstream I/O.
    db.execute(select(User.id).where(User.id == user.id).with_for_update())
    ref = db.execute(select(native_sessions).where(native_sessions.c.engine == body.engine, native_sessions.c.origin == origin,
        native_sessions.c.agent_id == body.agent_id, native_sessions.c.user_id == source_user, native_sessions.c.session_id == source_session)).mappings().first()
    if ref:
        conversation = db.execute(select(conversations).where(conversations.c.id == ref.conversation_id,
            conversations.c.owner == user.id).with_for_update()).mappings().first()
        if not conversation:
            raise HTTPException(404, "原生对话不存在")
        cid, ref_id = conversation.id, ref.id
    else:
        conversation = create_conversation(db, user.id, body.id, import_title(title, body.engine))
        cid, ref_id = conversation.id, str(uuid4())
        # An import creates a dedicated conversation. It never silently replaces
        # another native executor already attached to a populated conversation.
        if db.scalar(select(messages.c.id).where(messages.c.conversation_id == cid)):
            raise HTTPException(409, "请选择新的对话标识导入")
        if db.scalar(select(native_sessions.c.id).where(native_sessions.c.conversation_id == cid,
            native_sessions.c.engine == body.engine, native_sessions.c.origin == origin)):
            raise HTTPException(409, "这段对话已连接另一个原生会话，请导入到新对话")
        db.execute(native_sessions.insert().values(id=ref_id, conversation_id=cid, engine=body.engine, origin=origin,
            session_id=source_session, chat_id=body.native_id if body.engine == "qwenpaw" else None,
            user_id=source_user, agent_id=body.agent_id, synced_order=0))
    existing_run = db.execute(select(runs).where(runs.c.conversation_id == cid, runs.c.state.in_(ACTIVE_STATES))).mappings().first()
    if existing_run:
        db.commit()
        return conversation_view(db, user.id, cid)
    active = active_native_turn(detail) if body.engine == "deeptutor" else ({} if detail.get("status") == "running" else None)
    active_user = None
    if active is not None:
        if body.engine == "deeptutor":
            active_user = next((m for m in reversed(projected) if m["role"] == "user" and m["turn_id"] == active["id"]), None)
        else:
            active_user = next((m for m in reversed(projected) if m["role"] == "user"), None)
        if not active_user:
            raise HTTPException(409, "原生任务正在建立记录，请稍后重试导入")
    prior_import = db.execute(select(messages).where(messages.c.native_ref == ref_id).order_by(messages.c.ordinal)).mappings().all()
    path_ids = {m["native_id"] for m in projected}
    if any(m.native_message not in path_ids for m in prior_import):
        raise HTTPException(409, "原生会话分支已改变，原记录已保留，请先核对分支后再续接")
    local_runs = {r.id: r for r in db.execute(select(runs).where(runs.c.conversation_id == cid)).mappings()}
    local_clients = {r.payload.get("native_client_id") or r.id: r for r in local_runs.values()}
    current_local = None
    added, last_order, native_active_index = 0, 0, next((i for i, m in enumerate(projected) if active_user and m["native_id"] == active_user["native_id"]), len(projected))
    for index, message in enumerate(projected):
        if index > native_active_index:
            continue  # The native worker owns the unfinished response.
        if message["role"] == "user":
            current_local = local_clients.get(message["client_id"])
        if current_local:
            # This causal turn already has canonical messages. Associate it;
            # never copy the context-enriched native prompt into the chat again.
            if captured and message["native_id"] == last_assistant:
                local_message = db.execute(select(messages).where(messages.c.run_id == current_local.id, messages.c.role == "assistant")).mappings().first()
                if local_message:
                    db.execute(update(messages).where(messages.c.id == local_message.id).values(data={**local_message.data, "files": captured}))
            continue
        prior = next((r for r in prior_import if r.native_message == message["native_id"]), None)
        text = clean_reply(message["text"]) if message["role"] == "assistant" else message["text"]
        if prior and prior.text != text:
            raise HTTPException(409, "原生历史已被改写，当前导入记录保留原文，请先核对后再续接")
        if not prior:
            key = uuid5(NAMESPACE_URL, ref_id + ":" + message["native_id"])
            if append_message(db, cid, key, message["role"], text,
                {"imported": True, "engine": body.engine, "attachments": message["attachments"], "products": message["products"], "native_parent": message["parent"], **({"files": captured} if captured and message["native_id"] == last_assistant else {})},
                native_ref=ref_id, native_message=message["native_id"]):
                added += 1
        elif captured and message["native_id"] == last_assistant:
            db.execute(update(messages).where(messages.c.id == prior.id).values(data={**prior.data, "files": captured}))
    last_order = db.scalar(select(messages.c.ordinal).where(messages.c.conversation_id == cid).order_by(messages.c.ordinal.desc()).limit(1)) or 0
    if active is not None:
        native_turn = active.get("id")
        run_id = str(uuid5(NAMESPACE_URL, ref_id + ":active:" + (native_turn or active_user["native_id"])))
        partial = next((m["text"] for m in reversed(projected[native_active_index + 1:]) if m["role"] == "assistant"), "")
        payload = {"imported": True, "native_client_id": active_user["client_id"], "native_user_message": active_user["native_id"]}
        prior_run = db.execute(select(runs).where(runs.c.id == run_id)).mappings().first()
        if not prior_run:
            stamp = now_ms()
            db.execute(runs.insert().values(id=run_id, owner=user.id, conversation_id=cid, engine=body.engine,
                capability=active.get("capability", "chat"), text=active_user["text"], payload=payload,
                fingerprint=fingerprint_for(cid, [body.engine, source_session, native_turn, active_user["native_id"]]),
                state="recovering", created=stamp, updated=stamp, native_ref=ref_id, native_turn=native_turn,
                native_seq=0, dispatched=True, attempts=0, answer=partial, waiting=None, error="", cancel_requested=False, lease=None, lease_until=0))
            db.execute(update(messages).where(messages.c.native_ref == ref_id, messages.c.native_message == active_user["native_id"]).values(run_id=run_id))
            add_event(db, run_id, "status", {"phase": "recovering_imported_native_turn"})
        elif prior_run.state in ("failed", "interrupted"):
            # This is an explicit re-import of the same still-active native
            # task. Reattach to its event history; never submit its work again.
            db.execute(update(runs).where(runs.c.id == run_id).values(state="recovering", native_seq=0,
                error="", waiting=None, lease=None, lease_until=0, updated=now_ms()))
            add_event(db, run_id, "status", {"phase": "reattaching_existing_native_turn"})
    db.execute(update(native_sessions).where(native_sessions.c.id == ref_id).values(synced_order=last_order))
    db.execute(update(conversations).where(conversations.c.id == cid).values(updated=now_ms()))
    db.commit()
    return conversation_view(db, user.id, cid) | {"imported_messages": added}
