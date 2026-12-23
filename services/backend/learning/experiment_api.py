"""Authorized student view of a practical. Withhold calculation output until prediction."""

from secrets import choice
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update

from . import attempt_evidence, experiment_catalog as catalog, experiment_worker as worker
from .db import Asset
from .study_lab import audit_file
from .advice_policy import lock_owner
from .agent_store import now_ms
from .auth import Db, Principal
from .experiment_schema import opportunities as offers, attempts

router = APIRouter(prefix="/api/agent/opportunities")
NOT_FOUND = "本次实践不可用。"
STALE = "实践进度已变化，请重新打开。"


def card(row):
    summary = dict(
        opportunity_id=row.id,
        message_id=row.message_id,
        conversation_id=row.conversation_id,
        revision=row.revision,
        expires=row.expires,
    )
    if row.state in ("pending", "running"):
        return dict(**summary, state="pending")
    spec = catalog.CATALOG[row.template]
    return dict(
        **summary,
        state=row.state,
        template=row.template,
        version=row.version,
        kept=row.kept,
        title=spec["title"],
        why=row.plan["why"],
        basis=row.plan["basis"],
        minutes=spec["minutes"],
        focus=row.plan["focus"],
        fixed=spec["fixed"],
    )


def add_to_messages(db, owner, messages):
    targets = {m["id"]: m for m in messages if m["role"] == "assistant" and m.get("run_id")}
    if not targets:
        return
    now = now_ms()
    for row in db.execute(
        select(offers).where(
            offers.c.owner == owner,
            offers.c.message_id.in_(targets),
            ~offers.c.state.in_(worker.CLOSED),
            offers.c.expires > now,
        )
    ).mappings():
        if worker.current(db, row, now):
            m = targets[row.message_id]
            m["data"] = {**m["data"], "opportunity": card(row)}


def detail(row, info):
    result = dict(**card(row), source=info["source"])
    spec = catalog.CATALOG.get(row.template)
    if row.state not in ("predict", "lab", "transfer", "done"):
        return result
    p = row.progress
    result.update(parameters=row.plan["parameters"])
    if p.get("hint_at_" + row.state):
        result["hint"] = spec["hint"]
    if row.state in ("lab", "done"):
        result.update(
            observation=p["observation"],
            prediction=p["prediction"],
            basis_formula=spec["basis"],
            counterexample=spec["counterexample"],
            changes=p["changes"],
        )
    if row.state in ("transfer", "done"):
        trial = p["trial"].copy()
        if condition := trial.pop("condition", None):
            trial["scenario"] = catalog.CONDITIONS[condition]
        result["trial"] = trial
    if row.state == "done":
        result.update(evaluation=p["evaluation"], revisits=p.get("revisits", 0))
    return result


def get_row(db, owner, key, lock=False):
    query = select(offers).where(offers.c.owner == owner, offers.c.id == str(key))
    row = db.execute(query.with_for_update() if lock else query).mappings().first()
    if not row:
        raise HTTPException(404, NOT_FOUND)
    return row


def verify(db, row):
    if not (info := worker.current(db, row, now_ms())):
        raise HTTPException(404, NOT_FOUND)
    return info


@router.get("")
def saved(user: Principal, db: Db):
    now = now_ms()
    rows = db.execute(
        select(offers)
        .where(
            offers.c.owner == user.id,
            offers.c.kept,
            offers.c.state.in_(worker.VISIBLE),
            offers.c.expires > now,
        )
        .order_by(offers.c.created.desc())
    ).mappings()
    return {"items": [card(row) for row in rows if worker.current(db, row, now)]}


@router.get("/{key}")
def view(key: UUID, user: Principal, db: Db):
    row = get_row(db, user.id, key)
    return detail(row, verify(db, row))


@router.get("/{key}/csv/{asset_id}")
def measurements(key: UUID, asset_id: UUID, user: Principal, db: Db):
    row = get_row(db, user.id, key)
    verify(db, row)
    if row.template != "echo" or row.state not in ("lab", "done"):
        raise HTTPException(409, "请先完成预测，再核对实测数据。")
    source = dict(asset_id=str(asset_id), course_id=row.course_id)
    if not next(attempt_evidence.visible_sources(db, user.id, [source])):
        raise HTTPException(404, "本课程的 CSV 不可用")
    asset = db.get(Asset, str(asset_id))
    return dict(source="file", name=asset.name, audit=audit_file(asset))


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    request_id: UUID
    revision: int = Field(strict=True, ge=0)
    kind: Literal[
        "dismiss",
        "later",
        "keep",
        "forget",
        "start",
        "predict",
        "hint",
        "simulate",
        "transfer",
        "grade",
        "revisit",
    ]
    values: dict[str, bool | float | int | str | None] = Field(default_factory=dict, max_length=6)
    reason: str = Field(default="", max_length=600)
    assistance: Literal["none", "unknown", "guess", "hint", "solution"] = "unknown"


def advance(db, row, info, body, now):
    action = body.kind
    if row.state not in worker.VISIBLE:
        raise HTTPException(409, STALE)
    if action not in ("predict", "simulate", "grade") and body.values:
        raise HTTPException(422, "此操作不需要参数")
    if action not in ("predict", "grade") and (body.assistance != "unknown" or body.reason):
        raise HTTPException(422, "请在作答时提交思路")
    if action == "dismiss":
        return dict(state="dismissed", kept=False)
    if action == "later" and row.state == "offered":
        return dict(state="later")
    if action in ("keep", "forget"):
        return dict(kept=action == "keep", expires=now + 14 * worker.DAY if action == "keep" else row.expires)
    if action == "start" and row.state in ("later", "offered"):
        return dict(state="predict")
    progress = row.progress.copy()
    kind, seed = row.template, row.plan["parameters"]
    if action == "hint" and row.state in ("predict", "transfer"):
        progress.setdefault("hint_at_" + row.state, now)
    elif action == "predict" and row.state == "predict":
        graded = catalog.grade(kind, seed, body.values)
        progress["prediction"] = dict(
            values=body.values,
            reason=body.reason,
            at_ms=now,
            assistance="hint" if progress.get("hint_at_predict") else body.assistance,
            results=[report(r) for r in graded],
        )
        progress.update(
            changes=0, observation=catalog.verify(kind, seed, catalog.initial_controls(kind, seed))
        )
        return dict(state="lab", progress=progress)
    elif action == "simulate" and row.state == "lab":
        if progress["changes"] >= 200:
            raise HTTPException(409, "本次已核对 200 组条件，可以换题了。")
        progress["observation"] = catalog.verify(kind, seed, body.values)
        progress["changes"] += 1
    elif action == "transfer" and row.state == "lab":
        explored = [seed]
        for entry in db.scalars(
            select(attempts.c.entry).where(
                attempts.c.owner == row.owner,
                attempts.c.opportunity_id == row.id,
                attempts.c.kind == "simulate",
            )
        ):
            controls = entry["values"]
            if kind == "echo":
                explored.append(
                    dict(speed=seed["speed"], delay_us=controls["position"] * 2e6 / seed["speed"])
                )
            else:
                explored.append(controls)
        trial = catalog.unseen(kind, explored)
        catalog.preflight(kind, trial)
        if kind == "echo":
            trial["condition"] = choice(tuple(catalog.CONDITIONS))
        return dict(state="transfer", progress=dict(progress, trial=trial))
    elif action == "grade" and row.state == "transfer":
        checked = catalog.grade(kind, progress["trial"], body.values)
        hint = progress.get("hint_at_transfer")
        detail_rows = []
        for r in checked:
            r.update(
                reason=body.reason,
                assistance="hint" if hint else body.assistance,
                assistance_at=hint,
                assistance_timing="before" if hint or body.assistance in ("solution", "hint") else "unknown",
            )
            key = attempt_evidence.record_check(
                db,
                owner=row.owner,
                course=row.course_id,
                run_id=row.run_id,
                kind="experiment",
                instance=row.id,
                source=info["source"],
                record=r,
                at_ms=now,
            )
            detail_rows.append(dict(**report(r), evidence_id=key, assistance=r["assistance"]))
        return dict(state="done", progress=dict(progress, evaluation=detail_rows))
    elif action == "revisit" and row.state == "done":
        progress["revisits"] = progress.get("revisits", 0) + 1
    else:
        raise HTTPException(409, STALE)
    return dict(progress=progress)


def report(checked):
    return {k: checked[k] for k in ("skill_id", "label", "question", "answer", "correct", "feedback")}


@router.post("/{key}")
def command(key: UUID, body: Command, user: Principal, db: Db):
    lock_owner(db, user.id)
    row = get_row(db, user.id, key, lock=True)
    entry = body.model_dump(mode="json", exclude={"request_id"})
    old = (
        db.execute(
            select(attempts).where(
                attempts.c.opportunity_id == row.id,
                attempts.c.owner == user.id,
                attempts.c.request_id == str(body.request_id),
            )
        )
        .mappings()
        .first()
    )
    if old and old.entry != entry:
        raise HTTPException(409, "同一请求编号的内容不一致")
    if old and body.kind == "dismiss" and row.state == "dismissed":
        return dict(state="dismissed", receipt=old.receipt)
    info = verify(db, row)
    if old:
        return dict(**detail(row, info), receipt=old.receipt)
    if row.revision != body.revision:
        raise HTTPException(409, STALE)
    now = now_ms()
    try:
        fields = advance(db, row, info, body, now)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    revision = row.revision + 1
    receipt = dict(request_id=str(body.request_id), kind=body.kind, revision=revision, at_ms=now)
    db.execute(
        attempts.insert().values(
            id=str(uuid4()), owner=user.id, opportunity_id=row.id, entry=entry, receipt=receipt, **receipt
        )
    )
    db.execute(update(offers).where(offers.c.id == row.id).values(revision=revision, **fields))
    latest = get_row(db, user.id, key)
    response = dict(state="dismissed") if latest.state == "dismissed" else detail(latest, info)
    db.commit()
    return dict(**response, receipt=receipt)
