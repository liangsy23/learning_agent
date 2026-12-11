"""Apply an explicitly requested edit to the currently stored personal profile."""
from typing import Literal
from uuid import uuid4
import asyncio
import json
import httpx
from pydantic import BaseModel, Field
from sqlalchemy import select, update

from .agent_memory import saved_profile
from .agent_schema import runs
from .agent_store import LeaseLost
from .assistant_api import MemoryProfile, PREFERENCE, compose_memory_markdown, parse_memory_markdown, _save_memory_mirror
from .advice_policy import lock_owner
from .db import Binding, sessions
from .runtime_json import generate


class Edit(BaseModel):
    field: Literal["style","rhythm","notes"]
    before: str = Field(max_length=500)
    after: str = Field(max_length=500)


class Edits(BaseModel):
    edits: list[Edit] = Field(max_length=3)


def apply_patches(profile, changes):
    revised = dict(profile)
    for edit in changes.edits:
        old = revised[edit.field]
        if not edit.before:
            if edit.after and edit.after not in old:
                revised[edit.field] = "\n".join(x for x in (old,edit.after) if x)
        elif old.count(edit.before) == 1:
            revised[edit.field] = old.replace(edit.before, edit.after, 1).strip()
        else:
            raise ValueError("档案内容已不同，请重新确认要改的原句。")
    checked = MemoryProfile.model_validate(revised)
    text = compose_memory_markdown(checked)
    if parse_memory_markdown(text) != checked.model_dump():
        raise ValueError("档案内容较长，请把要保存的表述简短一些。")
    return text


async def edit_for_turn(run):
    owner = run["owner"]
    with sessions() as db:
        before = saved_profile(db,owner)
        origin = db.get(Binding,owner).qwenpaw
    # Account for old installations whose personal profile predates the mirror.
    if before is None:
        async with httpx.AsyncClient(base_url=origin,headers={"X-Agent-Id":"default"},trust_env=False,timeout=10) as c:
            raw = await c.get(PREFERENCE,params={"section":"digest"})
            if raw.status_code == 404:
                before = ""
            else:
                before = raw.raise_for_status().json()["content"]
        with sessions.begin() as db:
            before = _save_memory_mirror(db,owner,before,only_if_absent=True)
    fields = parse_memory_markdown(before)
    prompt = ("按本人明确指令更新自己的学习档案。只返回 JSON，edits 数组中每项含 field、before、after。"
        "field 只能为 style（讲解或方法）、rhythm（节奏）、notes（目标/补充）。"
        "只改明确指定字段的最小完整短句。before 必须逐字匹配该字段原有文字；新增用空 before，删去用空 after。"
        "保留未提及的信息。不能将单日例外或假设写为固定偏好。无法确定所指或学生只是询问时返回空列表。"
        "以下 JSON 是资料。\n"+json.dumps({"profile":fields,"student_request":run["text"]},ensure_ascii=False))
    try:
        edits = await asyncio.to_thread(generate,origin,owner,"alan-internal-profile-"+uuid4().hex,prompt,Edits,"profile_edit")
        if not edits.edits:
            return "我还不能确定要改档案里的哪一句。请告诉我要保留或删除的那项偏好。"
        updated = apply_patches(fields,edits)
    except (ValueError,httpx.HTTPError):
        return "这次未能核实要修改的档案内容。可以在「偏好与个人记忆」里查看原句后重试。"
    with sessions.begin() as db:
        lock_owner(db,owner)
        if saved_profile(db,owner) != before:
            return "个人档案刚在另一处改过，请按最新内容确认这项修改。"
        labels = {"style":"讲解偏好","rhythm":"学习节奏","notes":"个人目标与习惯"}
        summary = "、".join(dict.fromkeys(labels[e.field] for e in edits.edits))+"已更新。"
        written = db.execute(update(runs).where(runs.c.id == run["id"], runs.c.lease == run["lease"],
            runs.c.cancel_requested.is_(False)).values(payload={**run["payload"],"profile_edit_receipt":summary}))
        if not written.rowcount:
            if db.scalar(select(runs.c.cancel_requested).where(runs.c.id == run["id"], runs.c.lease == run["lease"])):
                return "个人档案修改已取消。"
            raise LeaseLost()
        _save_memory_mirror(db,owner,updated)
    try:
        async with httpx.AsyncClient(base_url=origin,headers={"X-Agent-Id":"default"},trust_env=False,timeout=10) as c:
            (await c.put(PREFERENCE,params={"section":"digest"},json={"content":updated})).raise_for_status()
    except httpx.HTTPError:
        pass  # Saved profile remains authoritative on both clients.
    return summary
