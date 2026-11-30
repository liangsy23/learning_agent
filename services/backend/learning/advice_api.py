import time
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert

from .advice_policy import Settings, lock_owner, quiet_until, settings
from .advice_schema import deliveries, jobs, outbox, preferences
from .auth import Db, Principal

router = APIRouter(prefix="/api/advice")


@router.get("/settings")
def get_settings(user: Principal, db: Db):
    return settings(db, user.id)


@router.put("/settings")
def configure(body: Settings, user: Principal, db: Db):
    lock_owner(db, user.id)
    stmt = insert(preferences).values(owner=user.id, settings=body.model_dump())
    db.execute(
        stmt.on_conflict_do_update(
            index_elements=["owner"], set_={"settings": stmt.excluded.settings}
        )
    )
    now = int(time.time())
    for kind in ("preview", "review"):
        if not getattr(body, kind):
            ids = select(jobs.c.id).where(jobs.c.owner == user.id, jobs.c.kind == kind)
            db.execute(
                update(outbox)
                .where(
                    outbox.c.job_id.in_(ids),
                    outbox.c.state.in_(["scheduled", "published"]),
                )
                .values(state="cancelled")
            )
    db.execute(
        update(jobs)
        .where(jobs.c.owner == user.id, jobs.c.state == "skipped")
        .values(due=now)
    )
    db.commit()
    return body


def listing(owner, now):
    return (
        select(outbox, jobs.c.reason, jobs.c.kind, jobs.c.lesson_id, jobs.c.expires)
        .join(jobs, jobs.c.id == outbox.c.job_id)
        .where(outbox.c.owner == owner, jobs.c.expires > now)
    )


@router.get("/unread")
def unread(user: Principal, db: Db):
    count = (
        listing(user.id, int(time.time()))
        .where(outbox.c.state == "published")
        .with_only_columns(func.count(outbox.c.id))
    )
    return {"count": db.scalar(count)}


@router.get("/inbox")
def inbox(user: Principal, db: Db):
    query = listing(user.id, int(time.time())).where(
        outbox.c.state.in_(["published", "seen", "ignored"])
    )
    return [
        dict(row)
        for row in db.execute(query.order_by(outbox.c.published.desc())).mappings()
    ]


@router.get("/decisions")
def decisions(user: Principal, db: Db):
    stmt = (
        select(
            jobs.c.id,
            jobs.c.kind,
            jobs.c.lesson_id,
            jobs.c.state,
            jobs.c.reason,
            jobs.c.due,
            jobs.c.expires,
            outbox.c.state.label("delivery"),
            outbox.c.acknowledged,
        )
        .outerjoin(outbox, outbox.c.job_id == jobs.c.id)
        .where(jobs.c.owner == user.id, jobs.c.reason != "")
        .order_by(jobs.c.expires.desc())
        .limit(50)
    )
    return [dict(row) for row in db.execute(stmt).mappings()]


@router.get("/android")
def pending(user: Principal, db: Db):
    now = int(time.time())
    p = settings(db, user.id)
    if not p.android or quiet_until(p, now) > now:
        return []
    rows = db.execute(
        listing(user.id, now).where(
            outbox.c.state == "published", outbox.c.channel == "both"
        )
    ).mappings()
    return [
        {
            "id": r.id,
            "edition": r.edition,
            "course": r.course,
            "kind": r.kind,
            "expires": r.expires,
            "acknowledged": r.acknowledged is not None,
        }
        for r in rows
        if getattr(p, r.kind)
    ]


class Change(BaseModel):
    action: Literal["seen", "ignore", "later", "ack"]
    edition: int = Field(ge=1)


@router.post("/{key}/action")
def act(key: UUID, body: Change, user: Principal, db: Db):
    lock_owner(db, user.id)
    now = int(time.time())
    row = (
        db.execute(listing(user.id, now).where(outbox.c.id == str(key)))
        .mappings()
        .first()
    )
    if not row:
        raise HTTPException(404, "建议已到期或不存在")
    if body.edition != row.edition:
        raise HTTPException(409, "建议已更新，请刷新")
    if body.action == "ack":
        if row.state == "published" and row.acknowledged is None:
            db.execute(
                update(outbox).where(outbox.c.id == row.id).values(acknowledged=now)
            )
            db.execute(
                update(deliveries)
                .where(
                    deliveries.c.message_id == row.id,
                    deliveries.c.edition == row.edition,
                )
                .values(android_ack=now)
            )
    elif (body.action, row.state) not in (("seen", "seen"), ("ignore", "ignored")):
        if row.state != "published":
            raise HTTPException(409, "这条建议已经处理")
        values = {"state": "seen" if body.action == "seen" else "ignored"}
        if body.action == "later":
            if now + 3600 >= row.expires:
                raise HTTPException(409, "一小时后建议已到期")
            values = dict(
                state="scheduled",
                available=now + 3600,
                edition=row.edition + 1,
                acknowledged=None,
            )
        db.execute(update(outbox).where(outbox.c.id == row.id).values(**values))
    db.commit()
    return {"id": row.id}
