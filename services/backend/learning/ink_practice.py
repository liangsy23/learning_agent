"""Confirmed handwriting mistakes and personal, locally graded practice."""
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from hashlib import sha256
import re
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from . import ink_university as university
from .auth import Db, Principal
from .db import Asset, InkPractice
from .ink_review import TITLES, review_transcript, solve_steps

router = APIRouter(prefix="/api/workspace/ink-practice", tags=["ink-practice"])
DAYS = (1, 3, 7, 14, 30)


class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    asset: UUID | None = None
    page: int | None = Field(default=None, ge=1, le=100000, strict=True)
    transcript: str = Field(min_length=1, max_length=4096)


class Attempt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1, strict=True)
    answer: str = Field(min_length=1, max_length=160)


def now():
    return datetime.now(timezone.utc)


def variant(key, revision, kind):
    """Use the same exercise on refresh. Neighboring solutions have different parity."""
    seed = sha256(f"ink-v1:{key}:{revision}:{kind}".encode()).digest()
    target = (2 * (seed[0] % 6) + 1 + revision % 2) * (-1 if seed[1] % 2 else 1)
    a = 2 + seed[2] % 8
    if kind == "equivalence":
        a = -a
    b = 0 if kind == "extra_roots" else (1 + seed[4] % 12) * (-1 if seed[5] % 2 else 1)
    rhs = a * target + b
    constant = f"{b:+}" if b else ""
    return f"{a}x{constant}={rhs}", target, a, b, rhs


def university_variant(row, revision):
    seed = sha256(f"university-v1:{row.id}:{revision}:{row.current_kind}".encode()).digest()
    return university.variant(row.current_kind, seed, revision)


def item(row, at):
    kind = row.current_kind
    data = dict(id=row.id, kind=kind, title=TITLES[kind],
                kinds=row.kinds, titles=[TITLES[k] for k in row.kinds],
                due_at=row.due_at.astimezone(timezone.utc), due=row.due_at <= at,
                revision=row.revision, passed=row.passed)
    if kind in university.TOPICS:
        problem, tex, hint = university_variant(row, row.revision)
        return dict(data, topic=university.TOPICS[kind], question=f"{university.TOPICS[kind]}：{problem}",
                    question_tex=tex, answer_hint=hint)
    return dict(data, question=f"解方程：{variant(row.id, row.revision, kind)[0]}")


@router.get("")
def upcoming(user: Principal, db: Db, due_only: bool = False):
    at = now()
    stmt = select(InkPractice).where(InkPractice.owner == user.id)
    if due_only:
        stmt = stmt.where(InkPractice.due_at <= at)
    return [item(row, at) for row in db.scalars(stmt.order_by(InkPractice.due_at, InkPractice.id))]


def locked(db, owner, key):
    return db.scalar(select(InkPractice).where(InkPractice.owner == owner, InkPractice.id == str(key))
                     .with_for_update().execution_options(populate_existing=True))


@router.post("")
def confirm(body: Confirmation, user: Principal, db: Db):
    key = str(body.id)
    asset = str(body.asset) if body.asset else None
    if asset and not db.scalar(select(Asset.id).where(
            Asset.owner == user.id, Asset.id == asset, ~Asset.internal_snapshot).with_for_update(read=True)):
        raise HTTPException(404, "找不到原资料。")
    fingerprint = sha256(body.transcript.encode()).hexdigest()
    row = locked(db, user.id, key)
    if not row:
        result = review_transcript(body.transcript)
        kinds = list(dict.fromkeys(issue["kind"] for issue in result["issues"] if issue["kind"] in TITLES))
        if result["status"] != "issues" or not kinds:
            raise HTTPException(422, "没有能确认的易错点，请先核对识读结果。")
        # Two simultaneous first confirmations may see no row. The composite
        # primary key serializes their inserts without resetting an existing plan.
        db.execute(insert(InkPractice).values(
            owner=user.id, id=key, asset=asset, page=body.page, fingerprint=fingerprint, kinds=kinds,
            current_kind=kinds[0], revision=1, passed=0, due_at=now(),
        ).on_conflict_do_nothing(index_elements=["owner", "id"]))
        row = locked(db, user.id, key)
    if row is None:
        raise HTTPException(409, "这条复核记录刚被删除，请刷新后再试。")
    if (row.fingerprint, row.asset, row.page) != (fingerprint, asset, body.page):
        raise HTTPException(409, "这次复核已保存其他内容，请刷新后再试。")
    result = item(row, now())
    db.commit()
    return result


def parse_answer(answer):
    text = answer.strip().translate(str.maketrans("＋－−＝÷", "+--=/"))
    text = text.replace("+/-", "±").replace(r"\pm", "±")
    match = re.fullmatch(r"(?:x[ \t]*=[ \t]*)?([+±-]?)[ \t]*(\d{1,12}(?:\.\d{1,12}|[ \t]*/[ \t]*\d{1,12})?)", text)
    if match:
        try:
            value = Fraction(re.sub(r"[ \t]", "", match[2]))
            return (-value if match[1] == "-" else value), match[1] == "±"
        except ZeroDivisionError:
            pass
    raise HTTPException(422, "请只填写最终数值，例如 3、-1/2 或 x=3。")


def mismatch(value, plus_minus, a, b, rhs, equation=None):
    if plus_minus:
        return "一次方程的未知数系数不为零，只有一个解，不需要写正负两个值。"
    source = f" {equation} " if equation else "原式"
    return f"代入{source}后左边为 {a * value + b}，右边为 {rhs}。"


def grade(row, value, plus_minus):
    equation, target, a, b, rhs = variant(row.id, row.revision, row.current_kind)
    if value == target and not plus_minus:
        return "correct", f"答对了。将 x={target} 代入 {equation}，两边都等于 {rhs}。"
    reason = mismatch(value, plus_minus, a, b, rhs, equation)
    if b:
        reason += f"两边同时{'减去' if b > 0 else '加上'} {abs(b)}，得到 {a}x={rhs - b}。"
    return "incorrect", reason + f"两边同时除以 {a}，得到 x={target}。"


def attempt_details(row, value, plus_minus):
    """Rebuild the just-graded variant, including replays of older receipts."""
    # The next question is already active. Only a correct answer advanced
    # the category, and the previous revision identifies the submitted problem.
    index = row.kinds.index(row.current_kind)
    if row.last_attempt["verdict"] == "correct":
        index -= 1
    _, _, a, b, rhs = variant(row.id, row.revision - 1, row.kinds[index])
    details = {"steps": solve_steps("x", a, b, rhs)}
    if row.last_attempt["verdict"] == "incorrect":
        details["diagnosis"] = mismatch(value, plus_minus, a, b, rhs)
    return details


@router.post("/{id}/attempt")
def attempt(id: UUID, body: Attempt, user: Principal, db: Db):
    row = locked(db, user.id, id)
    if row is None:
        raise HTTPException(404, "找不到这条练习。")
    # A university review contains a single topic, even when several rows need work.
    # A retry must be checked against the original variant, never the next one.
    is_university = row.current_kind in university.TOPICS
    if is_university:
        answer = university.answer_text(row.current_kind, body.answer)
        fingerprint = sha256(answer.encode()).hexdigest()
    else:
        if len(body.answer) > 64:
            raise HTTPException(422, "请填写 64 字以内的数值。")
        value, plus_minus = parse_answer(body.answer)
        fingerprint = sha256(f"{value}:{plus_minus}".encode()).hexdigest()
    fresh = body.revision == row.revision
    if not fresh and (body.revision != row.revision - 1 or not row.last_attempt
                      or row.last_attempt["fingerprint"] != fingerprint):
        raise HTTPException(409, "这道题已更新，请刷新后再作答。")
    if is_university:
        problem, _, _ = university_variant(row, body.revision)
        try:
            checked = university.compute(row.current_kind, problem, [answer])
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        verdict = "correct" if checked["checks"][0] else "incorrect"
        feedback = "答对了。" if verdict == "correct" else "这一步需要订正。"
        details = dict(steps=checked["steps"], answer_tex=checked["answer_tex"][0])
        if verdict == "incorrect":
            details["diagnosis"] = checked["explanation"]
    elif fresh:
        verdict, feedback = grade(row, value, plus_minus)
    at = now()
    if fresh:
        row.last_attempt = dict(fingerprint=fingerprint, verdict=verdict, feedback=feedback)
        row.revision += 1
        if verdict == "correct":
            row.passed += 1
            row.current_kind = row.kinds[(row.kinds.index(row.current_kind) + 1) % len(row.kinds)]
            # Cover every distinct mistake before lengthening the interval.
            rounds, pending = divmod(row.passed, len(row.kinds))
            row.due_at = at if pending else at + timedelta(days=DAYS[min(rounds, len(DAYS)) - 1])
        else:
            row.passed = 0
            row.due_at = at + timedelta(minutes=10)
    if not is_university:
        details = attempt_details(row, value, plus_minus)
    result = dict(verdict=row.last_attempt["verdict"], feedback=row.last_attempt["feedback"],
                  item=item(row, at), **details)
    db.commit()
    return result


@router.delete("/{id}", status_code=204)
def remove(id: UUID, user: Principal, db: Db):
    db.execute(delete(InkPractice).where(InkPractice.owner == user.id, InkPractice.id == str(id)))
    db.commit()
    return Response(status_code=204)
