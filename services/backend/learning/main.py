import logging
import os
import secrets
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

import httpx
from argon2.exceptions import VerifyMismatchError
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import select

from . import study, workspace
from .advice_api import router as advice_router
from .assistant_api import router as assistant_router
from .auth import Db, Principal, credential, digest, hasher
from .classroom import router as classroom_router
from .db import Asset, Binding, Session, User
from .learning_tools import router as tools_router
from .learning_tools import runtime_owner

app = FastAPI(title="Learning Backend", version="0.1.0")
app.include_router(classroom_router)
app.include_router(assistant_router)
app.include_router(advice_router)
app.include_router(tools_router)
app.include_router(workspace.router)
app.include_router(workspace.tools)
app.include_router(study.router)
store = Path(os.environ["FILE_ROOT"]).resolve()
store.mkdir(parents=True, exist_ok=True)
limit = 16 * 1024 * 1024
secure_cookie = os.getenv("COOKIE_SECURE", "true").lower() == "true"
log = logging.getLogger("uvicorn.error")
dummy_hash = hasher.hash(secrets.token_urlsafe())


@app.middleware("http")
async def track(request: Request, call_next):
    request.state.trace = uuid4().hex
    started = time.monotonic()
    if (
        request.method not in {"GET", "HEAD", "OPTIONS"}
        and request.url.path.startswith("/api/")
        and request.headers.get("x-learning-client") != "1"
    ):
        response = JSONResponse({"detail": "缺少客户端请求头"}, status_code=403)
    else:
        response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.trace
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    log.info(
        "request=%s method=%s status=%d duration_ms=%.0f",
        request.state.trace,
        request.method,
        response.status_code,
        (time.monotonic() - started) * 1000,
    )
    return response


@app.exception_handler(httpx.HTTPError)
async def upstream_error(request, exc):
    log.warning("upstream request=%s error=%s", request.state.trace, type(exc).__name__)
    return JSONResponse({"detail": "外部服务暂不可用"}, status_code=502)


@app.get("/health/ready")
def ready(db: Db):
    db.execute(select(User.id).limit(1))
    return {"status": "ready"}


class Login(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    password: SecretStr = Field(max_length=512)
    remember_session: bool = False


@app.post("/api/login")
def login(body: Login, response: Response, db: Db, mobile: bool = False):
    user = db.scalar(select(User).where(User.name == body.name))
    try:
        hasher.verify(
            user.password_hash if user else dummy_hash, body.password.get_secret_value()
        )
    except VerifyMismatchError:
        raise HTTPException(401, "账号或密码错误")
    if user is None:
        raise HTTPException(401, "账号或密码错误")
    token = secrets.token_urlsafe(40)
    db.add(
        Session(
            owner=user.id,
            digest=digest(token),
            expires=datetime.now(timezone.utc) + timedelta(days=7),
            persistent=mobile and body.remember_session,
        )
    )
    db.commit()
    if mobile:
        return {"token": token}
    response.set_cookie(
        "learning_session",
        token,
        httponly=True,
        secure=secure_cookie,
        samesite="strict",
        max_age=604800,
        path="/api",
    )
    return {"id": user.id, "name": user.name}


@app.post("/api/logout", status_code=204)
def logout(request: Request, user: Principal, db: Db):
    session = db.get(Session, digest(credential(request)))
    if session:
        db.delete(session)
        db.commit()
    response = Response(status_code=204)
    response.delete_cookie("learning_session", path="/api")
    return response


@app.get("/api/me")
def me(user: Principal):
    return {"id": user.id, "name": user.name}


def metadata(asset):
    return {"id": asset.id, "name": asset.name, "size": asset.size}


@app.get("/api/files")
def files(user: Principal, db: Db):
    return [
        metadata(a)
        for a in db.scalars(
            select(Asset).where(Asset.owner == user.id).order_by(Asset.name, Asset.id)
        )
    ]


@app.post("/api/files", status_code=201)
async def upload(
    request: Request,
    user: Principal,
    db: Db,
    name: str = Query(min_length=1, max_length=240),
):
    if any(ord(c) < 32 or c in "/\\" for c in name) or not name.strip():
        raise HTTPException(422, "文件名无效")
    asset = Asset(id=str(uuid4()), owner=user.id, name=name, size=0)
    path = store / asset.id
    try:
        with path.open("xb") as output:
            async for chunk in request.stream():
                asset.size += len(chunk)
                if asset.size > limit:
                    raise HTTPException(413, "文件上限为 16 MiB")
                output.write(chunk)
        db.add(asset)
        db.commit()
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return metadata(asset)


@app.get("/api/files/{asset_id}")
def download(asset_id: UUID, user: Principal, db: Db):
    asset = db.scalar(
        select(Asset).where(Asset.id == str(asset_id), Asset.owner == user.id)
    )
    if not asset:
        raise HTTPException(404, "文件不存在")
    return FileResponse(
        store / asset.id, filename=asset.name, media_type="application/octet-stream"
    )


def binding(db, user):
    value = db.get(Binding, user.id)
    if value is None:
        raise HTTPException(503, "当前账号尚未配置独立学习服务")
    return value


@app.get("/internal/runtime/probe")
def callback(request: Request, db: Db):
    owner = runtime_owner(request, db)
    return {"subject": owner, "receipt": request.state.trace}


def payload(user):
    return {
        "user_id": user.id,
        "session_id": f"phase1-{user.id}-{uuid4().hex}",
        "channel": "console",
        "input": [
            {
                "role": "user",
                "type": "message",
                "content": [
                    {
                        "type": "text",
                        "text": "Call foundation_probe once and return the subject and receipt exactly as returned.",
                    }
                ],
            }
        ],
    }


@app.post("/api/integrations/agent/tasks", status_code=202)
async def create_task(user: Principal, db: Db):
    url = binding(db, user).qwenpaw
    async with httpx.AsyncClient(trust_env=False, timeout=30) as client:
        r = await client.post(url + "/api/console/chat/task", json=payload(user))
        r.raise_for_status()
        return {"task_id": r.json()["task_id"]}


@app.get("/api/integrations/agent/tasks/{task_id}")
async def task(task_id: str, user: Principal, db: Db):
    if (
        not task_id.startswith("task-")
        or not task_id[5:].isalnum()
        or len(task_id) > 90
    ):
        raise HTTPException(404)
    async with httpx.AsyncClient(trust_env=False, timeout=15) as client:
        r = await client.get(
            binding(db, user).qwenpaw + "/api/console/chat/task/" + task_id
        )
        if r.status_code == 404:
            raise HTTPException(404)
        r.raise_for_status()
        return r.json()


@app.post("/api/integrations/agent/stream")
async def stream(user: Principal, db: Db):
    url = binding(db, user).qwenpaw + "/api/console/chat"
    client = httpx.AsyncClient(trust_env=False, timeout=90)
    try:
        r = await client.send(
            client.build_request("POST", url, json=payload(user)), stream=True
        )
        r.raise_for_status()
    except BaseException:
        await client.aclose()
        raise

    async def chunks():
        try:
            async for chunk in r.aiter_bytes():
                yield chunk
        finally:
            await r.aclose()
            await client.aclose()

    return StreamingResponse(
        chunks(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
    )


@app.get("/api/integrations/workspace/notebooks")
async def notebooks(user: Principal, db: Db):
    async with httpx.AsyncClient(trust_env=False, timeout=15) as client:
        r = await client.get(binding(db, user).deeptutor + "/api/notebooks")
        r.raise_for_status()
        return r.json()


@app.post("/api/integrations/workspace/notebooks", status_code=201)
async def notebook(user: Principal, db: Db):
    async with httpx.AsyncClient(trust_env=False, timeout=15) as client:
        r = await client.post(
            binding(db, user).deeptutor + "/api/notebooks", json={"name": "连接验证"}
        )
        r.raise_for_status()
        return r.json()["notebook"]
