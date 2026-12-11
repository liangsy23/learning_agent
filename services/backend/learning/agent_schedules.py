"""Native QwenPaw scheduling, with the same owned execution ledger as chat."""
import logging

import httpx
from datetime import datetime
from typing import Literal
from uuid import UUID, NAMESPACE_URL, uuid5
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from .auth import Db, Principal
from .agent_schema import native_sessions, runs, conversations, ACTIVE_STATES
from .agent_store import enqueue, fingerprint_for, run_view, owned_run, append_message, now_ms
from .agent_native import QwenPaw, NativeFailure, NativeRejected, text_content, qwenpaw_cron_session, native_messages
from .agent_imports import source_allowed
from .workspace import binding
from .db import sessions, Binding
from .reply_style import clean_reply
from sqlalchemy import update

router = APIRouter(prefix="/api/agent/schedules", tags=["agent"])


class ScheduleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    conversation_id: UUID
    title: str = Field(min_length=1, max_length=160)
    text: str = Field(min_length=1, max_length=8000)
    run_at: datetime
    timezone: str = Field(default="Asia/Shanghai", min_length=1, max_length=100)
    repeat_every_days: int | None = Field(default=None, ge=1)

    @field_validator("run_at")
    @classmethod
    def aware(cls, value):
        if value.tzinfo is None:
            raise ValueError("请提供带时区的执行时间")
        return value


class ScheduleAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    conversation_id: UUID
    action: Literal["pause", "resume", "delete"]


def adapter_for(db, owner):
    return QwenPaw({"origin": binding(db, owner).qwenpaw, "agent_id": "default"})


def check_job(db, owner, origin, job):
    target = (job.get("dispatch") or {}).get("target") or {}
    if not source_allowed(db, owner, "qwenpaw", origin, "default", target.get("user_id", ""), target.get("session_id", "")):
        raise HTTPException(404, "任务不存在")
    return job


async def owned_job(db, owner, adapter, key):
    response = await adapter.http.get("/api/cron/jobs/" + str(key))
    if response.status_code == 404:
        raise HTTPException(404, "任务不存在")
    response.raise_for_status()
    value = response.json()
    check_job(db, owner, adapter.ref["origin"], value["spec"])
    return value


async def execution_state(adapter, key, view):
    """Native job definitions persist, but their in-memory state resets.

    Recover completed status from the real persisted execution history, using
    the same run_at value as the live manager (and hence the same result ID).
    """
    state = dict(view.get("state") or {})
    if state.get("last_status") == "running":
        return state
    history = await adapter.request("GET", f"/api/cron/jobs/{key}/history")
    completed = [r for r in history if r.get("status") in ("success", "error", "cancelled") and r.get("run_at")]
    if completed:
        latest = max(completed, key=lambda r: datetime.fromisoformat(r["run_at"].replace("Z", "+00:00")))
        state.update(last_run_at=latest["run_at"], last_status=latest["status"], last_error=latest.get("error"))
    return state


@router.get("")
async def list_schedules(user: Principal, db: Db):
    adapter = adapter_for(db, user.id)
    try:
        rows = await adapter.request("GET", "/api/cron/jobs")
        output = []
        for row in rows:
            try:
                check_job(db, user.id, adapter.ref["origin"], row)
            except HTTPException:
                continue
            view = await owned_job(db, user.id, adapter, row["id"])
            output.append({"id": row["id"], "title": row["name"], "enabled": row["enabled"],
                "schedule": row["schedule"], "state": await execution_state(adapter, row["id"], view), "text": (row.get("meta") or {}).get("alan_request") or "\n".join(text_content(m) for m in ((row.get("request") or {}).get("input") or []) if isinstance(m, dict)),
                "conversation_id": (row.get("meta") or {}).get("alan_conversation")})
        return output
    finally:
        await adapter.close()


@router.get("/{key}/history")
async def schedule_history(key: UUID, user: Principal, db: Db):
    adapter = adapter_for(db, user.id)
    try:
        await owned_job(db, user.id, adapter, key)
        return await adapter.request("GET", f"/api/cron/jobs/{key}/history")
    finally:
        await adapter.close()


def queue_schedule(db, owner, body, key=None, *, followup_only=False):
    data = body.model_dump(mode="json")
    if isinstance(body, ScheduleInput) and "repeat_every_days" not in body.model_fields_set:
        # Preserve old request fingerprints and distinguish a legacy edit from explicitly stopping repeats.
        data.pop("repeat_every_days")
    payload = {"schedule": data, "schedule_job": str(key or body.id), "schedule_action": "save" if isinstance(body, ScheduleInput) else body.action, "schedule_creating": key is None}
    if followup_only:
        payload["followup_only"] = True
    text = f"安排任务：{body.title}" if isinstance(body, ScheduleInput) else {"pause": "暂停任务", "resume": "继续任务", "delete": "结束任务"}[body.action]
    fingerprint = fingerprint_for(body.conversation_id, payload)
    run, _ = enqueue(db, owner, body.conversation_id, body.id, text, "qwenpaw", "schedule", payload, fingerprint)
    result = run_view(run)
    db.commit()
    return result


@router.post("", status_code=202)
def create_schedule(body: ScheduleInput, user: Principal, db: Db):
    return queue_schedule(db, user.id, body)


@router.put("/{key}", status_code=202)
async def replace_schedule(key: UUID, body: ScheduleInput, user: Principal, db: Db):
    if db.scalar(select(runs.c.id).where(runs.c.id == str(body.id))):
        owned_run(db, user.id, body.id)
        return queue_schedule(db, user.id, body, key)
    adapter = adapter_for(db, user.id)
    try:
        await owned_job(db, user.id, adapter, key)
        return queue_schedule(db, user.id, body, key)
    finally:
        await adapter.close()


@router.post("/{key}/action", status_code=202)
async def schedule_action(key: UUID, body: ScheduleAction, user: Principal, db: Db):
    if db.scalar(select(runs.c.id).where(runs.c.id == str(body.id))):
        owned_run(db, user.id, body.id)
        return queue_schedule(db, user.id, body, key)
    adapter = adapter_for(db, user.id)
    try:
        await owned_job(db, user.id, adapter, key)
        return queue_schedule(db, user.id, body, key)
    finally:
        await adapter.close()


async def execute_schedule(adapter, run, ref, dispatch):
    """A lost write response is reconciled, never blindly executed again."""
    payload, key = run["payload"], run["payload"]["schedule_job"]
    action, body = payload["schedule_action"], payload["schedule"]
    response = await adapter.http.get(f"/api/cron/jobs/{key}")
    existing = response.json()["spec"] if response.is_success else None
    if response.status_code not in (200, 404):
        response.raise_for_status()
    if existing:
        with sessions() as db:
            check_job(db, run["owner"], ref["origin"], existing)
    if action == "save":
        if existing and (existing.get("meta") or {}).get("alan_operation") == run["id"]:
            return "已安排：" + body["title"]
        if existing and payload.get("schedule_creating"):
            raise NativeRejected("已有原生任务使用此标识，请刷新后重新创建")
        if run["dispatched"]:
            raise NativeFailure("尚不能确认任务是否已保存，请核对任务列表后再操作")
        previous = (existing or {}).get("schedule") or {}
        schedule = {**previous, "type": "once", "run_at": body["run_at"], "timezone": body["timezone"]}
        if previous.get("type") == "cron":
            raise NativeRejected("这个任务使用原生自定义时间规则，请在原生任务设置中修改")
        if "repeat_every_days" in body:
            schedule["repeat_every_days"] = body["repeat_every_days"]
        spec = {"id": key, "name": body["title"], "enabled": existing.get("enabled", True) if existing else True,
            "schedule": schedule,
            "task_type": "agent", "request": {"input": [{"type": "message", "role": "user", "content": [{"type": "text", "text": "这是一项用户已安排的工作。执行前调用 learning_conversation 读取同一会话的最新更正，避免使用旧参数。"
                "该工具不可用且所需信息不足时，说明缺少什么，不搜索运行时的内部记录。需要交付文件时用 write_file 或 edit_file 保存，"
                "这样学生能在阿蓝打开实际成果。只执行下面这项工作，遵守用户给定的文件与资料边界：\n\n" + body["text"]}]}]},
            "dispatch": {"type": "channel", "channel": "console", "target": {"user_id": ref["user_id"], "session_id": ref["session_id"]}, "silent": True},
            "runtime": {"max_concurrency": 1, "timeout_seconds": 180, "misfire_grace_seconds": 120, "tool_safety": False},
            "save_result_to_inbox": True, "meta": {"alan_operation": run["id"], "alan_conversation": run["conversation_id"], "alan_request": body["text"]}}
        dispatch()
        await adapter.request("PUT", f"/api/cron/jobs/{key}", json=spec)
        return "已安排：" + body["title"]
    if action == "delete" and existing is None:
        return "任务已结束"
    if not existing:
        raise NativeRejected("原生任务不存在")
    if action in ("pause", "resume") and existing.get("enabled") == (action == "resume"):
        return "任务已暂停" if action == "pause" else "任务已继续"
    if run["dispatched"]:
        raise NativeFailure("尚不能确认操作结果，请核对任务列表")
    dispatch()
    if action == "delete":
        await adapter.request("DELETE", f"/api/cron/jobs/{key}")
        return "任务已结束"
    await adapter.request("POST", f"/api/cron/jobs/{key}/{action}")
    return "任务已暂停" if action == "pause" else "任务已继续"


async def collect_schedule_results(owner, conversation=None):
    """Read real dedicated cron chats, scoped by their owned target mapping."""
    with sessions() as db:
        bound = db.get(Binding, owner)
        if not bound:
            return []
        origin = bound.qwenpaw
        owned = set(db.execute(select(conversations.c.id).where(conversations.c.owner == owner)).scalars())
    adapter = QwenPaw({"origin": origin, "agent_id": "default"})
    output = []
    try:
        jobs = await adapter.request("GET", "/api/cron/jobs")
        for job in jobs:
            cid = (job.get("meta") or {}).get("alan_conversation")
            if cid not in owned or conversation and cid != conversation:
                continue
            with sessions() as db:
                check_job(db, owner, origin, job)
            view = await adapter.request("GET", "/api/cron/jobs/" + job["id"])
            state = await execution_state(adapter, job["id"], view)
            if state.get("last_status") not in ("success", "error", "cancelled") or not state.get("last_run_at"):
                continue
            result_id = str(uuid5(NAMESPACE_URL, origin + ":cron:" + job["id"] + ":" + state["last_run_at"]))
            from .agent_schema import messages
            with sessions() as db:
                recorded = db.execute(select(messages).where(messages.c.id == result_id, messages.c.conversation_id == cid)).mappings().first()
                if recorded:
                    # Later native workspace edits cannot rewrite an already
                    # captured execution result or replace its file snapshots.
                    output.append({"id": recorded.id, "conversation_id": cid, "text": recorded.text, "data": recorded.data})
                    continue
            target = job["dispatch"]["target"]
            child = QwenPaw({"origin": origin, "agent_id": "default", "user_id": target["user_id"],
                "session_id": qwenpaw_cron_session(target["session_id"], job["id"])})
            try:
                detail = await child.detail()
                from .agent_files import capture_files
                files = await capture_files(child, owner, detail)
            finally:
                await child.close()
            visible = native_messages("qwenpaw", detail or {})
            last_user = max((i for i, m in enumerate(visible) if m["role"] == "user"), default=-1)
            message = next((m for m in reversed(visible[last_user + 1:]) if m["role"] == "assistant" and m["text"]), None)
            if not message:
                continue
            output.append({"id": result_id,
                "conversation_id": cid, "text": clean_reply(message["text"]), "data": {
                    "kind": "scheduled_result", "schedule_id": job["id"], "title": job["name"], "state": state["last_status"],
                    "products": message["products"], "attachments": message["attachments"], "files": files}})
        return output
    finally:
        await adapter.close()


async def sync_schedule_results():
    with sessions() as db:
        owners = list(db.execute(select(Binding.owner)).scalars())
    for owner in owners:
        try:
            results = await collect_schedule_results(owner)
        except (httpx.HTTPError, NativeFailure, NativeRejected, HTTPException) as error:
            logging.getLogger(__name__).warning("unable to sync a schedule account type=%s", type(error).__name__)
            continue
        for result in results:
            with sessions.begin() as db:
                cid = result["conversation_id"]
                if not db.scalar(select(conversations.c.id).where(conversations.c.id == cid, conversations.c.owner == owner).with_for_update(skip_locked=True)):
                    continue
                if db.scalar(select(runs.c.id).where(runs.c.conversation_id == cid, runs.c.state.in_(ACTIVE_STATES))):
                    continue
                if append_message(db, cid, result["id"], "assistant", result["text"], result["data"]):
                    db.execute(update(conversations).where(conversations.c.id == cid).values(updated=now_ms()))
