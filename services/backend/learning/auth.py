from datetime import datetime, timezone
from hashlib import sha256
from typing import Annotated

from argon2 import PasswordHasher
from fastapi import Depends, HTTPException, Request
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session as OrmSession

from .db import Session, User, database

hasher = PasswordHasher()
Db = Annotated[OrmSession, Depends(database)]


def digest(token: str):
    return sha256(token.encode()).hexdigest()


def credential(request: Request):
    auth = request.headers.get("authorization")
    if auth:
        scheme, _, value = auth.partition(" ")
        return value if scheme.lower() == "bearer" else ""
    return request.cookies.get("learning_session", "")


def current(request: Request, db: Db):
    valid = and_(
        Session.persistent.is_(False), Session.expires > datetime.now(timezone.utc)
    )
    if request.headers.get("authorization", "").lower().startswith("bearer "):
        valid = or_(valid, Session.persistent.is_(True))
    user = db.scalar(
        select(User)
        .join(Session, Session.owner == User.id)
        .where(
            Session.digest == digest(credential(request)),
            valid,
        )
    )
    if not user:
        raise HTTPException(401, "请先登录")
    # A sibling tab may have changed the shared login cookie since the
    # notebook was opened. Never attribute a stale tab's work to the new owner.
    scope = request.headers.get("X-Alan-Account-Scope")
    if scope is not None and scope != digest(str(user.id)):
        raise HTTPException(403, "已切换账号，请刷新后再继续。")
    return user


Principal = Annotated[User, Depends(current)]
