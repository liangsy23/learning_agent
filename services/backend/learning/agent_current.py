"""Restore a conversation across devices, including the pre-0.7 chat."""
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

import httpx
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from . import local_model
from .agent_imports import NativeImport, import_native
from .agent_schema import conversations, runs
from .agent_store import conversation_view, create_conversation, owned_conversation
from .agent_ui_schema import preferences
from .followup_schema import practices
from .auth import Db, Principal
from .db import Binding

router = APIRouter(prefix="/api/agent", tags=["agent"])


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID | None = None


@router.post("/current")
async def current(body: Selection, user: Principal, db: Db, limit: int | None = Query(default=None, ge=1, le=200)):
    chosen = str(body.id) if body.id else db.scalar(select(preferences.c.conversation_id).where(preferences.c.owner == user.id))
    if chosen:
        row = owned_conversation(db, user.id, chosen)
        if row.archived:
            if body.id:
                raise HTTPException(409, "请先恢复这段对话")
            chosen = None
    if not chosen:
        chosen = db.scalar(select(conversations.c.id).where(conversations.c.owner == user.id, conversations.c.archived.is_(False),
            ~conversations.c.id.in_(select(practices.c.conversation_id)),
            ~conversations.c.id.in_(select(runs.c.conversation_id).where(runs.c.owner == user.id,
                runs.c.payload["followup_only"].as_boolean().is_(True))))
            .order_by(conversations.c.updated.desc()).limit(1))
    if not chosen:
        ever_created = db.scalar(select(conversations.c.id).where(conversations.c.owner == user.id).limit(1))
        chosen = str(uuid4()) if ever_created else str(uuid5(NAMESPACE_URL, "alan-personal:" + user.id))
        bound = db.get(Binding, user.id)
        if bound and not ever_created and not local_model.enabled(bound.qwenpaw):
            # Migrate the old personal session once, preserving its executor
            # and history. Failed reads never replace old history with empty data.
            async with httpx.AsyncClient(base_url=bound.qwenpaw, trust_env=False, timeout=30,
                headers={"X-Agent-Id": "default"}) as client:
                response = await client.get("/api/chats", params={"user_id": user.id, "channel": "console"})
                response.raise_for_status()
                legacy = next((c for c in response.json() if c["session_id"] == "learning-" + user.id and c["user_id"] == user.id), None)
            if legacy:
                imported = await import_native(NativeImport(id=chosen, engine="qwenpaw", native_id=legacy["id"]), user, db)
                chosen = imported["id"]
        create_conversation(db, user.id, chosen, "与阿蓝的对话")
    query = insert(preferences).values(owner=user.id, conversation_id=chosen)
    if body.id:
        query = query.on_conflict_do_update(index_elements=[preferences.c.owner], set_={"conversation_id": chosen})
    else:
        # A concurrent explicit selection wins over a default initialisation.
        existing = db.scalar(select(preferences.c.conversation_id).where(preferences.c.owner == user.id))
        if existing and db.scalar(select(conversations.c.archived).where(conversations.c.id == existing)):
            query = query.on_conflict_do_update(index_elements=[preferences.c.owner], set_={"conversation_id": chosen})
        else:
            query = query.on_conflict_do_nothing(index_elements=[preferences.c.owner])
    db.execute(query)
    db.commit()
    selected = db.scalar(select(preferences.c.conversation_id).where(preferences.c.owner == user.id))
    return conversation_view(db, user.id, selected, limit)
