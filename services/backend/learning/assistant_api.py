"""Student-facing chat projection of one authenticated QwenPaw console session."""

import json
import re
from datetime import datetime
from zoneinfo import ZoneInfo
from uuid import UUID

import anyio
import httpx
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from .advice_schema import preferences, schedule as lessons
from .auth import Db, Principal
from .classroom_schema import courses, personal_evidence, recordings
from .db import Binding
from .workspace_schema import activities
from .reply_style import clean_reply, REPLY_STYLE

router = APIRouter(prefix="/api/assistant")
PREFERENCE = "/api/workspace/memory/learning-preferences.md"
SOURCE = re.compile(r"\[来源:([0-9a-fA-F-]{36}):(\d{1,9})\]")
CONTEXT_PREFIX = re.compile(r"^\[当前伴学上下文[^\n]*\]\n+", re.MULTILINE)
TOOLS = {"learning_questions", "learning_lesson_evidence"}

TOOL_LABELS = {
    "learning_lessons": ("正在查阅近期课表与课次", "已查阅近期课表与课次"),
    "learning_lesson_evidence": ("正在调取课堂原声与课件依据", "已调取课堂录音与课件依据"),
    "learning_questions": ("正在检索你标记过的课堂疑问", "已核对你标记过的课堂疑问"),
    "learning_notes": ("正在读取你的学习笔记", "已读取学习笔记"),
    "learning_material_page": ("正在翻阅课程课件原页", "已翻阅课程课件对应页"),
    "learning_edit_note": ("正在协同更新你的学习笔记", "已协同更新学习笔记"),
    "learning_create_note": ("正在保存笔记", "已保存笔记"),
    "learning_assign_note": ("正在整理笔记归属", "已更新笔记课程归属"),
    "learning_delete_note": ("正在清理重复笔记", "已删除指定笔记"),
    "learning_annotate_page": ("正在为你写入课件批注", "已写入课件本页批注"),
    "memory_search": ("正在回忆你的学习偏好与习惯", "已结合你的个人学习记忆"),
}

STUDY_TOOLS = {
    "learning_notes",
    "learning_material_page",
    "learning_edit_note",
    "learning_create_note",
    "learning_assign_note",
    "learning_delete_note",
    "learning_annotate_page",
    "memory_search",
    "learning_lessons",
    "learning_lesson_evidence",
    "learning_questions",
    "foundation_probe",
    "learning_set_reminder",
    "learning_plan", "learning_reschedule", "learning_rest",
}


LOOKUP_TOOLS = TOOLS | {
    "learning_lessons", "learning_material_page", "learning_notes", "memory_search"
}

def runtime(user, db):
    binding = db.get(Binding, user.id)
    if not binding:
        raise HTTPException(503, "当前账号尚未绑定学习助手")
    return binding.qwenpaw


def session_id(owner):
    return "learning-" + owner


class ChatContext(BaseModel):
    model_config = ConfigDict(extra="forbid")
    course: str = Field(default="", max_length=120)
    asset_id: UUID | None = None
    asset_name: str = Field(default="", max_length=240)
    page: int | None = Field(default=None, ge=1, le=5000)
    note_id: UUID | None = None
    note_title: str = Field(default="", max_length=200)
    recording_id: UUID | None = None
    start_ms: int | None = Field(default=None, ge=0)


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=4000)
    context: ChatContext | None = None

    @field_validator("text")
    @classmethod
    def plain_question(cls, value):
        value = value.strip()
        if not value or value.startswith("/"):
            raise ValueError("请输入学习问题")
        return value


def format_contextual_input(body: Question) -> str:
    ctx = body.context
    if not ctx:
        return body.text
    parts = []
    if ctx.course:
        parts.append(f"课程={ctx.course}")
    if ctx.asset_id:
        label = ctx.asset_name or str(ctx.asset_id)
        parts.append(f"资料={label}(asset_id={ctx.asset_id}" + (f", 第{ctx.page}页)" if ctx.page else ")"))
    if ctx.note_id:
        title = ctx.note_title or str(ctx.note_id)
        parts.append(f"笔记={title}(note_id={ctx.note_id})")
    if ctx.recording_id:
        sec = f", 位置={ctx.start_ms // 1000}s" if ctx.start_ms is not None else ""
        parts.append(f"课堂录音={ctx.recording_id}{sec}")
    if not parts:
        return body.text
    return f"[当前伴学上下文: {'；'.join(parts)}]\n{body.text}"


class Preference(BaseModel):
    text: str = Field(max_length=1200)


class MemoryProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    style: str = Field(default="", max_length=500)
    rhythm: str = Field(default="", max_length=400)
    notes: str = Field(default="", max_length=500)


def parse_memory_markdown(text: str) -> dict[str, str]:
    raw = (text or "").strip()
    if not raw:
        return {"style": "", "rhythm": "", "notes": ""}
    sections = {"style": [], "rhythm": [], "notes": []}
    current = "style"
    for line in raw.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            heading = stripped.lstrip("#").strip()
            if "目标" in heading or "补充" in heading or "关注" in heading:
                current = "notes"
                continue
            if "节奏" in heading or "习惯" in heading or "时间" in heading:
                current = "rhythm"
                continue
            if "偏好" in heading or "讲解" in heading or "风格" in heading:
                current = "style"
                continue
        sections[current].append(line)
    return {k: "\n".join(v).strip() for k, v in sections.items()}


def compose_memory_markdown(profile: MemoryProfile) -> str:
    blocks = []
    if profile.style.strip():
        blocks.append("## 讲解偏好\n" + profile.style.strip())
    if profile.rhythm.strip():
        blocks.append("## 学习节奏\n" + profile.rhythm.strip())
    if profile.notes.strip():
        blocks.append("## 补充习惯与目标\n" + profile.notes.strip())
    return "\n\n".join(blocks)


def _save_memory_mirror(db, owner: str, text: str, *, only_if_absent=False):
    from .advice_policy import lock_owner
    lock_owner(db, owner)
    existing = dict(
        db.scalar(select(preferences.c.settings).where(preferences.c.owner == owner))
        or {}
    )
    if only_if_absent and "memory_mirror" in existing:
        # Recheck after locking: a user may have saved/cleared the profile
        # while the legacy native GET was in flight.
        current = str(existing["memory_mirror"] or "")
        db.commit()
        return current
    existing["memory_mirror"] = text
    stmt = insert(preferences).values(owner=owner, settings=existing)
    db.execute(
        stmt.on_conflict_do_update(
            index_elements=["owner"], set_={"settings": stmt.excluded.settings}
        )
    )
    db.commit()
    return text


@router.get("/preference")
async def preference(user: Principal, db: Db):
    from .agent_memory import saved_profile
    current = saved_profile(db, user.id)
    if current is not None:
        return {"text": current}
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
    _save_memory_mirror(db, user.id, body.text)
    return {"text": body.text}


@router.get("/memory")
async def get_memory(user: Principal, db: Db):
    stored_prefs = dict(
        db.scalar(select(preferences.c.settings).where(preferences.c.owner == user.id))
        or {}
    )
    raw_text = str(stored_prefs.get("memory_mirror") or "")
    bound = db.get(Binding, user.id)
    synced = False
    if bound:
        try:
            async with httpx.AsyncClient(
                headers={"X-Agent-Id": "default"}, trust_env=False, timeout=10
            ) as client:
                r = await client.get(
                    bound.qwenpaw + PREFERENCE, params={"section": "digest"}
                )
                if r.status_code == 200:
                    native_text = r.json().get("content", "")
                    if "memory_mirror" not in stored_prefs:
                        # Adopt a legacy native profile only once. A centrally
                        # saved empty profile is authoritative as well.
                        raw_text = _save_memory_mirror(db, user.id, native_text, only_if_absent=True)
                    synced = native_text.strip() == raw_text.strip()
                elif r.status_code == 404:
                    synced = not raw_text
        except httpx.HTTPError:
            pass
    course_names = list(
        db.scalars(
            select(courses.c.name)
            .where(courses.c.owner == user.id)
            .order_by(courses.c.name)
        )
    )
    q_rows = (
        db.execute(
            select(
                personal_evidence.c.segment,
                recordings.c.id.label("recording_id"),
                recordings.c.segments,
                courses.c.name.label("course"),
            )
            .select_from(personal_evidence)
            .join(recordings, recordings.c.id == personal_evidence.c.recording_id)
            .join(lessons, lessons.c.id == recordings.c.lesson_id)
            .join(courses, courses.c.id == lessons.c.course_id)
            .where(
                personal_evidence.c.owner == user.id,
                personal_evidence.c.kind == "student_question",
            )
            .order_by(lessons.c.starts.desc())
            .limit(8)
        )
        .mappings()
        .all()
    )
    doubts = []
    for row in q_rows:
        segs = row.segments or []
        if 0 <= row.segment < len(segs):
            doubts.append(
                {
                    "course": row.course,
                    "recording_id": row.recording_id,
                    "segment": row.segment,
                    "start_ms": segs[row.segment]["start_ms"],
                    "quote": segs[row.segment]["text"][:80],
                }
            )
    from .attempt_evidence import evidence_for, next_steps, personal_history
    from .study_progress import restricted
    import time
    if not personal_history(db, user.id) or restricted(db, user.id, int(time.time())):
        doubts = []
    weak_topics = next_steps(evidence_for(db, user.id))
    parsed = parse_memory_markdown(raw_text)
    return {
        **parsed,
        "text": raw_text,
        "synced": synced,
        "courses": course_names[:12],
        "doubts": doubts,
        "weak_topics": weak_topics,
    }


@router.patch("/memory")
async def patch_memory(body: MemoryProfile, user: Principal, db: Db):
    from .advice_policy import lock_owner
    from .agent_memory import saved_profile

    if saved_profile(db, user.id) is None:
        await get_memory(user, db)
    lock_owner(db, user.id)
    existing = parse_memory_markdown(saved_profile(db, user.id) or "")
    return await update_memory(MemoryProfile(**(existing | body.model_dump(exclude_unset=True))), user, db)


@router.put("/memory")
async def update_memory(body: MemoryProfile, user: Principal, db: Db):
    from .advice_policy import lock_owner

    lock_owner(db, user.id)
    text = compose_memory_markdown(body)
    bound = db.get(Binding, user.id)
    synced = False
    if bound:
        try:
            async with httpx.AsyncClient(
                headers={"X-Agent-Id": "default"}, trust_env=False, timeout=15
            ) as client:
                r = await client.put(
                    bound.qwenpaw + PREFERENCE,
                    params={"section": "digest"},
                    json={"content": text},
                )
                r.raise_for_status()
                synced = True
        except httpx.HTTPError:
            pass
    _save_memory_mirror(db, user.id, text)
    return {**parse_memory_markdown(text), "text": text, "synced": synced}


def extract_turn_artifacts(message):
    steps = []
    receipts = []
    for part in message.get("content") or []:
        data = part.get("data") or {}
        if not isinstance(data, dict):
            continue
        name = data.get("name")
        if name in TOOL_LABELS:
            steps.append({"name": name, "label": TOOL_LABELS[name][1]})
        if data.get("state") != "success":
            continue
        try:
            payload = json.loads(data.get("output") or "{}")
        except (ValueError, TypeError):
            continue
        if not isinstance(payload, dict):
            continue
        if name in ("learning_set_reminder", "learning_reschedule"):
            reminder = payload.get("reminder")
            if isinstance(reminder, dict) and isinstance(reminder.get("id"), str) and type(reminder.get("remind_at")) is int:
                receipts.append({"kind": "reminder", "goal_id": reminder["id"], "edition": reminder["remind_at"]})
        elif name in ("learning_create_note", "learning_edit_note") and isinstance(payload.get("note"), dict):
            note = payload["note"]
            source = note.get("source") if isinstance(note.get("source"), dict) else {}
            page = source.get("page")
            content = str(note.get("content") or "")
            lines = [ln.strip() for ln in content.splitlines() if ln.strip()]
            receipts.append(
                {
                    "kind": "note",
                    "note_id": note.get("id"),
                    "title": note.get("title", "学习笔记"),
                    "revision": note.get("revision"),
                    **({"created": True} if name == "learning_create_note" and note.get("created") is True
                       and type(note.get("revision")) is int and note["revision"] == 1 else {}),
                    **({"page": page} if source.get("asset_id") and type(page) is int and page > 0 else {}),
                    "line_count": max(1, len(lines)),
                    "preview": lines[-1][:90] if lines else "已更新笔记内容",
                }
            )
        elif name == "learning_annotate_page" and isinstance(
            payload.get("material"), dict
        ):
            mat = payload["material"]
            content = str(mat.get("annotation") or "")
            receipts.append(
                {
                    "kind": "annotation",
                    "asset_id": mat.get("asset_id"),
                    "title": mat.get("name", "课程资料"),
                    "page": mat.get("page", 1),
                    "version": mat.get("annotation_version"),
                    "line_count": max(1, len(content.splitlines())) if content else 0,
                    "preview": content[:90] if content else "已清空本页批注",
                }
            )
    return steps, receipts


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
    reply = None
    turn_steps = {}
    turn_receipts = []
    for msg in messages:
        kind = msg.get("type")
        if kind in {"plugin_call", "plugin_call_output"}:
            steps, receipts = extract_turn_artifacts(msg)
            for step in steps:
                turn_steps[step["name"]] = step
            turn_receipts.extend(receipts)
        if kind in {"reasoning", "plugin_call"}:
            reply = None
            continue
        if kind == "plugin_call_output":
            reply = None
            refs.update(source_index(msg))
            continue
        role = msg.get("role")
        if kind != "message" or role not in ("assistant", "user"):
            continue
        if role == "user":
            if reply:
                visible.append(reply)
                reply = None
            refs.clear()
            turn_steps.clear()
            turn_receipts.clear()
        elif msg.get("status") not in (None, "completed"):
            continue
        text = "".join(
            p.get("text", "")
            for p in msg.get("content") or []
            if p.get("type") == "text"
        )
        if role == "user":
            text = CONTEXT_PREFIX.sub("", text)
        if not text.strip():
            continue
        if role == "assistant":
            text, sources = resolve_citations(text, refs)
            text = clean_reply(text)
            reply = {"role": role, "text": text, "sources": sources}
            if turn_steps:
                reply["steps"] = list(turn_steps.values())
            if turn_receipts:
                reply["receipts"] = list(turn_receipts)
        else:
            visible.append({"role": role, "text": text, "sources": []})
    if reply:
        visible.append(reply)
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


def detect_stream_tool(event: dict) -> tuple[str, str, str] | None:
    name = None
    done = False
    if event.get("type") in ("plugin_call", "plugin_call_output"):
        done = event.get("type") == "plugin_call_output"
        for part in event.get("content") or []:
            data = part.get("data") or {}
            if isinstance(data, dict) and data.get("name"):
                name = data["name"]
                if data.get("state") == "success":
                    done = True
                break
    elif isinstance(event.get("data"), dict) and event["data"].get("name"):
        name = event["data"]["name"]
        done = event["data"].get("state") == "success"
    if name and name in TOOL_LABELS:
        running_label, done_label = TOOL_LABELS[name]
        return name, ("done" if done else "running"), (done_label if done else running_label)
    return None


async def visible_reply_frames(lines):
    parents = {}
    phase = None
    seen_tools = set()
    buffers = {}
    current_message = None
    displayed = ""
    async for line in lines:
        if not line.startswith("data:"):
            continue
        raw = line[5:].strip()
        if not raw or raw == "[DONE]":
            continue
        event = json.loads(raw)
        if not isinstance(event, dict):
            continue
        if event.get("error") or event.get("status") == "failed":
            break
        tool_hit = detect_stream_tool(event)
        if tool_hit and tool_hit[:2] not in seen_tools:
            seen_tools.add(tool_hit[:2])
            yield frame("tool", name=tool_hit[0], state=tool_hit[1], label=tool_hit[2])
        if event.get("object") == "message" and isinstance(event.get("id"), str):
            parents[event["id"]] = (event.get("type"), event.get("role"))
            if event.get("type") == "plugin_call" and displayed:
                displayed = ""
                yield frame("replace", text="")
        if event.get("object") == "content" and isinstance(event.get("msg_id"), str):
            parent = parents.get(event["msg_id"])
            data = event.get("data")
            next_phase = None
            if (parent == ("plugin_call", "assistant") and isinstance(data, dict)
                    and data.get("name") in LOOKUP_TOOLS):
                next_phase = "retrieving"
            elif parent == ("message", "assistant") and event.get("type") == "text":
                next_phase = "answering"
                key = event["msg_id"]
                if key != current_message:
                    current_message = key
                    if displayed:
                        displayed = ""
                        yield frame("replace", text="")
                text = event.get("text")
                if isinstance(text, str):
                    buffers[key] = buffers.get(key, "") + text if event.get("delta") else text
                    # History-only markers can arrive across token boundaries.
                    visible = re.sub(r"\[来源:[^\]]*(?:\]|$)|【出处[^】]*(?:】|$)", "", buffers[key])
                    visible = clean_reply(visible, streaming=True)
                    if visible != displayed:
                        if visible.startswith(displayed):
                            yield frame("delta", text=visible[len(displayed):])
                        else:
                            yield frame("replace", text=visible)
                        displayed = visible
            if next_phase and next_phase != phase:
                phase = next_phase
                yield frame("status", phase=phase)
        if event.get("status") == "completed" and isinstance(event.get("output"), list):
            # Reconcile incremental display with the final verified transcript.
            messages = visible_messages(event["output"])
            if messages and messages[-1]["role"] == "assistant":
                yield frame("done", message=messages[-1])
                return
            break
    yield frame("error", text="助手未完成回答，可以重试")


@router.post("/chat")
async def chat(body: Question, user: Principal, db: Db):
    url = runtime(user, db)
    from .assessment_scope import receive, review
    rule = receive(db, user.id, body.text)
    held, ended = None, False
    if rule:
        held, ended = await anyio.to_thread.run_sync(review, db, user.id, body.text, rule)
        db.commit()
    if held:
        return StreamingResponse(iter([frame("delta", text=held), frame("done", message={
            "role":"assistant", "text":held, "sources":[]})]), media_type="application/x-ndjson")
    contextual_input = format_contextual_input(body)
    if ended:
        contextual_input = "学生明确已交卷，可以正常复盘原题。\n" + contextual_input
    payload = {
        "user_id": user.id,
        "session_id": session_id(user.id),
        "channel": "console",
        "input": [
            {
                "role": "user",
                "type": "message",
                "content": [{"type": "text", "text": "[当前伴学上下文: 当前时间=" + datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds") + "]\n" + contextual_input}],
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
            async for visible in visible_reply_frames(upstream.aiter_lines()):
                yield visible
        except (httpx.HTTPError, ValueError):
            yield frame("error", text="助手连接中断，请刷新会话")
        finally:
            with anyio.CancelScope(shield=True):
                await upstream.aclose()
                await client.aclose()

    return StreamingResponse(
        stream(), media_type="application/x-ndjson", headers={"X-Accel-Buffering": "no"}
    )
