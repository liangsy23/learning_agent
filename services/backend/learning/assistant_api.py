"""Student-facing chat projection of one authenticated QwenPaw console session."""

import json
import re
from uuid import UUID

import httpx
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .auth import Db, Principal
from .db import Binding

router = APIRouter(prefix="/api/assistant")
PREFERENCE = "/api/workspace/memory/learning-preferences.md"
SOURCE = re.compile(r"\[来源:([0-9a-fA-F-]{36}):(\d{1,9})\]")
TOOLS = {"learning_questions", "learning_lesson_evidence"}


STUDY_TOOLS = {
    "learning_notes",
    "learning_material_page",
    "learning_edit_note",
    "learning_annotate_page",
    "memory_search",
    "learning_lessons",
    "learning_lesson_evidence",
    "learning_questions",
    "foundation_probe",
}


def runtime(user, db):
    binding = db.get(Binding, user.id)
    if not binding:
        raise HTTPException(503, "当前账号尚未绑定学习助手")
    return binding.qwenpaw


def session_id(owner):
    return "learning-" + owner


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=4000)

    @field_validator("text")
    @classmethod
    def plain_question(cls, value):
        value = value.strip()
        if not value or value.startswith("/"):
            raise ValueError("请输入学习问题")
        return value


class Preference(BaseModel):
    text: str = Field(max_length=1200)


@router.get("/preference")
async def preference(user: Principal, db: Db):
    async with httpx.AsyncClient(
        headers={"X-Agent-Id": "default"}, trust_env=False, timeout=20
    ) as client:
        r = await client.get(
            runtime(user, db) + PREFERENCE, params={"section": "digest"}
        )
        if r.status_code == 404:
            return {"text": ""}
        r.raise_for_status()
        return {"text": r.json()["content"]}


@router.put("/preference")
async def save_preference(body: Preference, user: Principal, db: Db):
    async with httpx.AsyncClient(
        headers={"X-Agent-Id": "default"}, trust_env=False, timeout=20
    ) as client:
        r = await client.put(
            runtime(user, db) + PREFERENCE,
            params={"section": "digest"},
            json={"content": body.text},
        )
        r.raise_for_status()
    return {"text": body.text}


def source_index(message):
    refs = {}
    for part in message.get("content") or []:
        data = part.get("data") or {}
        if (
            not isinstance(data, dict)
            or data.get("name") not in TOOLS
            or data.get("state") != "success"
        ):
            continue
        try:
            result = json.loads(data["output"])
        except (ValueError, TypeError, KeyError):
            continue

        def remember(rid, course, seg, evidence=None):
            try:
                key = str(UUID(rid))
                i = int(seg["segment"])
                ms = int(seg["start_ms"])
            except (ValueError, TypeError, KeyError):
                return
            refs[(key, i)] = {
                "recording_id": key,
                "segment": i,
                "start_ms": ms,
                "course": course,
                "quote": seg.get("quote", ""),
                "material_id": (evidence or {}).get("material_id"),
                "chapter": (evidence or {}).get("chapter", ""),
            }

        for q in result.get("questions", []):
            remember(q["recording_id"], q["course"], q)
        for record in result.get("recordings", []):
            evidence = {e["segment"]: e for e in record.get("teaching_evidence", [])}
            for seg in record.get("segments", []):
                remember(
                    record["recording_id"],
                    result["course"],
                    seg,
                    evidence.get(seg["segment"]),
                )
    return refs


def resolve_citations(text, refs):
    sources = []

    def cite(match):
        ref = refs.get((match[1].lower(), int(match[2])))
        if not ref:
            return "【出处待核实】"
        if ref not in sources:
            sources.append(ref)
        return f"【出处 {sources.index(ref) + 1}】"

    return SOURCE.sub(cite, text), sources


def visible_messages(messages):
    visible = []
    refs = {}
    for msg in messages:
        if msg.get("type") == "plugin_call_output":
            refs.update(source_index(msg))
            continue
        role = msg.get("role")
        if msg.get("type") != "message" or role not in ("assistant", "user"):
            continue
        if role == "user":
            refs.clear()
        text = "".join(
            p.get("text", "")
            for p in msg.get("content") or []
            if p.get("type") == "text"
        )
        if not text.strip():
            continue
        if role == "assistant":
            text, sources = resolve_citations(text, refs)
        else:
            sources = []
        visible.append({"role": role, "text": text, "sources": sources})
    return visible


@router.get("/history")
async def history(user: Principal, db: Db):
    url = runtime(user, db)
    async with httpx.AsyncClient(
        headers={"X-Agent-Id": "default"}, trust_env=False, timeout=30
    ) as client:
        r = await client.get(
            url + "/api/chats", params={"user_id": user.id, "channel": "console"}
        )
        r.raise_for_status()
        match = next(
            (
                c
                for c in r.json()
                if c["session_id"] == session_id(user.id) and c["user_id"] == user.id
            ),
            None,
        )
        if not match:
            return {"messages": [], "running": False}
        r = await client.get(url + "/api/chats/" + str(UUID(match["id"])))
        r.raise_for_status()
        data = r.json()
        return {
            "messages": visible_messages(data["messages"]),
            "running": data["status"] == "running",
        }


def frame(event, **fields):
    return json.dumps({"event": event, **fields}, ensure_ascii=False) + "\n"


@router.post("/chat")
async def chat(body: Question, user: Principal, db: Db):
    url = runtime(user, db)
    payload = {
        "user_id": user.id,
        "session_id": session_id(user.id),
        "channel": "console",
        "input": [
            {
                "role": "user",
                "type": "message",
                "content": [{"type": "text", "text": body.text}],
            }
        ],
    }
    client = httpx.AsyncClient(
        headers={"X-Agent-Id": "default"},
        trust_env=False,
        timeout=httpx.Timeout(180, connect=10),
    )
    try:
        # An existing Phase 1 binding may still point to a general-purpose workspace.
        tools = await client.get(url + "/api/tools")
        tools.raise_for_status()
        if any(t["enabled"] and t["name"] not in STUDY_TOOLS for t in tools.json()):
            raise HTTPException(503, "请先为此账号启用专用学习助手配置")
        upstream = await client.send(
            client.build_request("POST", url + "/api/console/chat", json=payload),
            stream=True,
        )
        if upstream.status_code == 409:
            raise HTTPException(409, "当前会话正在回答，请稍后刷新")
        upstream.raise_for_status()
    except BaseException:
        await client.aclose()
        raise

    async def stream():
        try:
            async for line in upstream.aiter_lines():
                if not line.startswith("data:"):
                    continue
                raw = line[5:].strip()
                if not raw or raw == "[DONE]":
                    continue
                event = json.loads(raw)
                if event.get("error") or event.get("status") == "failed":
                    break
                if (
                    event.get("object") == "content"
                    and event.get("type") == "text"
                    and event.get("delta")
                    and event.get("text")
                ):
                    yield frame("delta", text=event["text"])
                elif event.get("status") == "completed" and isinstance(
                    event.get("output"), list
                ):
                    replies = [
                        m
                        for m in visible_messages(event["output"])
                        if m["role"] == "assistant"
                    ]
                    if replies:
                        yield frame("done", message=replies[-1])
                        return
                    break
            yield frame("error", text="助手未完成回答，请稍后刷新会话")
        except (httpx.HTTPError, ValueError):
            yield frame("error", text="助手连接中断，请刷新会话")
        finally:
            await upstream.aclose()
            await client.aclose()

    return StreamingResponse(
        stream(), media_type="application/x-ndjson", headers={"X-Accel-Buffering": "no"}
    )
