"""Lock, re-resolve and score the step attached to a reviewed answer."""
import time
from typing import Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update

from . import attempt_evidence, personal_teaching, teaching_probe
from .advice_policy import lock_owner
from .agent_schema import conversations, native_sessions, runs
from .auth import Db, Principal
from .db import Binding
from .learning_skills import digest
from .teaching_schema import decisions

router = APIRouter(prefix="/api/agent/teaching")
CHANGED = "原答、资料或授权已变化，请回到当前题目重新提问。"


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID
    revision: int = Field(strict=True, ge=0)
    choice: int = Field(strict=True, ge=0, le=3)
    reason: str = Field(default="", max_length=600)
    assistance: Literal["unknown", "none", "hint", "solution", "guess"] = "unknown"


def authorized_review(db, row):
    """Recompute the original snapshot, allowing later answers but honoring revocations."""
    from .followup_evidence import course_review

    cid = row["conversation_id"]
    owner = row["owner"]
    valid = db.scalar(select(conversations.c.id).where(conversations.c.id == cid,
                      conversations.c.owner == owner, ~conversations.c.archived))
    if not valid:
        return None
    if row.get("native_ref"):
        origin = db.scalar(select(native_sessions.c.origin).join(Binding, Binding.owner == owner).where(
            native_sessions.c.id == row["native_ref"], native_sessions.c.conversation_id == cid,
            native_sessions.c.origin == Binding.qwenpaw))
        if not origin:
            return None
    prior = course_review(db, row)
    if not prior or digest(prior) != row["payload"].get("review_dependency"):
        return None
    return prior


def active(db, row):
    return not row["payload"].get("review_dependency") or bool(authorized_review(db, row))


def save(db, row, reviewed, stamp):
    """Called under the run lock, only after the independent review succeeded."""
    plan = personal_teaching.decide(db, row)
    if not plan or plan["dependencies"] != reviewed["dependencies"]:
        return False
    item = {}
    if plan["stage"] == "probe":
        operation = plan["operation"]
        history = attempt_evidence.evidence_for(db, row.owner, skill_id=operation["skill_id"])
        seen = {x["variant"] for x in history} | {operation["variant"]}
        item = teaching_probe.next_item(operation, seen)
        if not item:
            return False
    source = plan["source"]
    db.execute(decisions.insert().values(run_id=row.id, owner=row.owner, source=source,
        course_id=source["course_id"], operation=plan["operation"], dependencies=plan["dependencies"],
        stage=plan["stage"], exercise=item, revision=0, replies=[], at_ms=stamp))
    return True


def load(db, owner, key, *, lock=False):
    key = str(key)
    query = select(decisions).where(decisions.c.owner == owner, decisions.c.run_id == key)
    row = db.execute(query.with_for_update() if lock else query).mappings().first()
    run = db.execute(select(runs).join(conversations, conversations.c.id == runs.c.conversation_id).where(
        runs.c.id == key, runs.c.owner == owner, runs.c.state == "completed",
        conversations.c.owner == owner, ~conversations.c.archived)).mappings().first()
    if not row or not run:
        raise HTTPException(404, "本次核对不可用。")
    current = authorized_review(db, run)
    if not current or row.dependencies != current.get("dependencies") or not current.get("teaching"):
        raise HTTPException(409, CHANGED)
    scope = next(attempt_evidence.visible_sources(db, owner, [row.source]))
    if not scope:
        raise HTTPException(409, CHANGED)
    return row, dict(current["teaching"], asset_name=scope.get("asset_name"))


def present(row, plan, *, summary=False):
    info = dict(run_id=row.run_id, stage=row.stage, revision=row.revision, reason=plan["reason"],
                source=row.source, skill=row.operation["label"], common=plan["common"])
    if plan.get("asset_name"):
        info["source"] = dict(row.source, name=plan["asset_name"])
    if summary:
        return info
    info["records"] = [dict(id=r["id"], course=r["course"], label=r["label"], state=r["state"],
                            answered_at_ms=r["answered_at_ms"]) for r in plan["records"]]
    if row.replies:
        info["feedback"] = row.replies[-1]["feedback"]
    if row.stage in ("resume", "skip"):
        info.update(change=plan["change"], limit=plan["limit"])
    elif row.exercise:
        info["probe"] = teaching_probe.public(row.exercise)
        if row.replies:
            info["probe"]["prompt"] = f"换一组条件（第 {row.revision + 1} 次）。" + info["probe"]["prompt"]
    return info


def message_view(db, owner, key, data, text):
    public = {k:v for k,v in data.items() if k != "teaching_ref"}
    try:
        if data.get("teaching_ref"):
            row, plan = load(db, owner, key)
            public["teaching"] = present(row, plan, summary=True)
        else:
            run = db.execute(select(runs).where(runs.c.id == key, runs.c.owner == owner)).mappings().first()
            if not run or not active(db, run):
                return {}, CHANGED
        return public, text
    except HTTPException as error:
        if error.status_code not in (404,409):
            raise
        return {}, CHANGED


@router.get("/{key}")
def read(key: UUID, user: Principal, db: Db):
    return present(*load(db, user.id, key))


@router.post("/{key}/answer")
def answer(key: UUID, body: Answer, user: Principal, db: Db):
    lock_owner(db, user.id)
    row, plan = load(db, user.id, key, lock=True)
    request_id = str(body.request_id)
    signature = digest(body.model_dump(mode="json"))
    for reply in row.replies:
        if reply["id"] == request_id:
            if signature != reply["digest"]:
                raise HTTPException(409, "这个编号已经用于另一个答案。")
            return present(row, plan)
    if row.revision != body.revision or row.stage not in ("probe","repair") or not row.exercise:
        raise HTTPException(409, "本轮已提交，刷新后查看。")
    stamp = max(time.time_ns() // 1_000_000, row.at_ms + 1)
    item = row.exercise
    correct = item["correct"] == body.choice
    feedback = "这一步核对正确，接回原题。" if correct else item["feedback"]
    # Preserve the actual point in the student's private history only after submission.
    prompt = item["prompt"]
    if "point" in item:
        r, x = item["point"]
        prompt += f"（电阻圆 {r:g}、电抗弧 {x:+g}）"
    record = dict(row.operation, variant=item["variant"], question=prompt, answer=item["options"][body.choice],
                  reason=body.reason.strip(), correct=correct, feedback=feedback, version=1,
                  assistance=body.assistance, assistance_timing="before" if body.assistance != "unknown" else "unknown")
    instance = str(uuid5(NAMESPACE_URL, f"alan:probe:{row.run_id}:{row.revision}"))
    attempt_evidence.record_check(db, owner=user.id, course=row.course_id, run_id=row.run_id,
        kind="probe", instance=instance, source=row.source, record=record, at_ms=stamp)
    replies = [*row.replies, dict(id=request_id, digest=signature, variant=item["variant"], feedback=feedback)]
    next_item = {}
    stage = "resume" if correct else "repair"
    if not correct:
        previous = attempt_evidence.evidence_for(db, user.id, skill_id=row.operation["skill_id"])
        used = {h["variant"] for h in previous} | {r["variant"] for r in replies} | {row.operation["variant"]}
        next_item = teaching_probe.next_item(row.operation, used)
        if not next_item:
            stage, next_item = "paused", {}
            replies[-1]["feedback"] += " 暂时没有新的条件了，可以回原页看例题。"
    db.execute(update(decisions).where(decisions.c.run_id == row.run_id, decisions.c.owner == user.id).values(
        revision=row.revision + 1, exercise=next_item, stage=stage, replies=replies, at_ms=stamp))
    result = present(*load(db, user.id, key))
    db.commit()
    return result
