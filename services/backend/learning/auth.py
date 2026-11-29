from datetime import datetime, timezone
from hashlib import sha256
from typing import Annotated

from argon2 import PasswordHasher
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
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
    user = db.scalar(
        select(User)
        .join(Session, Session.owner == User.id)
        .where(
            Session.digest == digest(credential(request)),
            Session.expires > datetime.now(timezone.utc),
        )
    )
    if not user:
        raise HTTPException(401, "请先登录")
    return user


Principal = Annotated[User, Depends(current)]
