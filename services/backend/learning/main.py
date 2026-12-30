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
from sqlalchemy import and_, select
from sqlalchemy.exc import IntegrityError

from . import continuations
from . import ink_practice, ink_review, ink_solve, local_model, study, study_journal, visual_study, workbook, workbook_sync, workspace
from .reading_state import router as reading_router
from .reading_state import tools as reminder_tools
from .catalog import router as catalog_router
from .evidence_api import router as evidence_router
from .teaching_api import router as teaching_router
from .experiment_api import router as experiment_router
from .advice_api import router as advice_router
from .followup_api import router as followup_router
from .study_suggestions import router as study_suggestions_router
from .study_week import router as study_week_router
from .schedule_intents import router as schedule_intent_router
from .assessment_scope import router as assessment_router
from .planning_tools import router as planning_router
from .exams import router as exams_router
from .voice_input import router as voice_router
from .assistant_api import router as assistant_router
from .agent_api import router as agent_router
from .agent_imports import router as agent_imports_router
from .agent_current import router as agent_current_router
from .agent_products import router as agent_products_router
from .report_shares import router as report_shares_router
from .library_search import router as library_search_router
from .agent_schedules import router as agent_schedules_router
from .agent_knowledge import router as agent_knowledge_router
from .auth import Db, Principal, credential, digest, hasher
from .classroom import owned, router as classroom_router
from .lesson_marks import router as lesson_marks_router
from .lesson_routes import router as lesson_routes_router
from .classroom_schema import courses, lessons, terms
from .db import Asset, Binding, Session, User
from .learning_tools import router as tools_router
from .study_decision import router as study_tools_router
from .learning_tools import runtime_owner

app = FastAPI(title="Learning Backend", version="0.10.0")
app.include_router(classroom_router)
app.include_router(lesson_marks_router)
app.include_router(lesson_routes_router)
app.include_router(evidence_router)
app.include_router(teaching_router)
app.include_router(experiment_router)
app.include_router(catalog_router)
app.include_router(assistant_router)
app.include_router(agent_router)
app.include_router(agent_imports_router)
app.include_router(agent_current_router)
app.include_router(agent_products_router)
app.include_router(report_shares_router)
app.include_router(library_search_router)
app.include_router(agent_schedules_router)
app.include_router(agent_knowledge_router)
app.include_router(advice_router)
app.include_router(assessment_router)
app.include_router(followup_router)
app.include_router(study_suggestions_router)
app.include_router(study_week_router)
app.include_router(schedule_intent_router)
app.include_router(planning_router)
app.include_router(exams_router)
app.include_router(voice_router)
app.include_router(tools_router)
app.include_router(study_tools_router)
from . import note_additions
app.include_router(note_additions.router)
app.include_router(workspace.router)
app.include_router(visual_study.router)
app.include_router(ink_review.router)
app.include_router(workbook.router)
app.include_router(continuations.router)
app.include_router(workbook_sync.router)
app.include_router(ink_solve.router)
app.include_router(ink_practice.router)
app.include_router(study_journal.router)
app.include_router(reading_router)
app.include_router(reminder_tools)
app.include_router(workspace.tools)
app.include_router(study.router)
store = Path(os.environ["FILE_ROOT"]).resolve()
store.mkdir(parents=True, exist_ok=True)
limit = 64 * 1024 * 1024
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


def user_info(user, db):
    result = {"id": user.id, "name": user.name}
    if os.environ.get("ALAN_LOCAL_MODEL_KEY"):
        bound = db.get(Binding, user.id)
        if bound and local_model.enabled(bound.qwenpaw):
            result["local_model"] = local_model.MODEL
    return result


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
    return user_info(user, db)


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
def me(user: Principal, db: Db):
    return user_info(user, db)


def file_metadata(owner):
    return (
        select(
            Asset.id,
            Asset.name,
            Asset.size,
            Asset.course_id,
            courses.c.name.label("course"),
            terms.c.name.label("term"),
            Asset.lesson_id,
        )
        .select_from(Asset)
        .outerjoin(
            courses, and_(courses.c.id == Asset.course_id, courses.c.owner == owner)
        )
        .outerjoin(
            terms, and_(terms.c.id == courses.c.term_id, terms.c.owner == owner)
        )
        .where(Asset.owner == owner)
    )


IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}


def asset_role(name: str) -> str:
    return "attachment" if Path(name).suffix.lower() in IMAGE_SUFFIXES else "courseware"


def format_asset_row(row) -> dict:
    item = dict(row)
    item["role"] = asset_role(item.get("name") or "")
    return item


def asset_view(db, asset):
    return format_asset_row(
        db.execute(file_metadata(asset.owner).where(Asset.id == asset.id)).mappings().one()
    )


def completed_upload(db, candidate, declared_size, *, inferred_course=False):
    saved = db.get(Asset, candidate.id)
    if saved and (
        saved.owner != candidate.owner
        or saved.name != candidate.name
        or (not inferred_course and saved.course_id != candidate.course_id)
        or saved.lesson_id != candidate.lesson_id
        or (declared_size is not None and saved.size != declared_size)
    ):
        raise HTTPException(409, "上传编号冲突，请重新选择文件")
    return saved


def file_assignment(db, owner, course_id, lesson_id):
    course = str(course_id) if course_id else None
    lesson = str(lesson_id) if lesson_id else None
    if course:
        owned(db, courses, course, owner)
    if lesson:
        lesson_course = owned(db, lessons, lesson, owner).course_id
        if course and course != lesson_course:
            raise HTTPException(422, "课次不属于所选课程")
        if course is None:
            owned(db, courses, lesson_course, owner)
        course = lesson_course
    return course, lesson


@app.get("/api/files")
def files(user: Principal, db: Db):
    return [
        format_asset_row(row)
        for row in db.execute(
            file_metadata(user.id).where(Asset.internal_snapshot.is_(False)).order_by(Asset.name, Asset.id)
        ).mappings()
    ]


@app.post("/api/files", status_code=201)
async def upload(
    request: Request,
    user: Principal,
    db: Db,
    name: str = Query(min_length=1, max_length=240),
    course_id: UUID | None = None,
    lesson_id: UUID | None = None,
    upload_id: UUID | None = None,
    suggest_course: bool = False,
):
    if any(ord(c) < 32 or c in "/\\" for c in name) or not name.strip():
        raise HTTPException(422, "文件名无效")
    length = request.headers.get("content-length", "")
    declared_size = int(length) if length.isascii() and length.isdecimal() else None
    if declared_size is not None and declared_size > limit:
        raise HTTPException(413, "文件上限为 64 MiB")
    course, lesson = file_assignment(db, user.id, course_id, lesson_id)
    inferred_course = suggest_course and not course
    if inferred_course:
        from .agent_knowledge import search_key
        filename = search_key(Path(name).stem)
        candidates = [(len(key), row.id) for row in db.execute(select(courses.c.id, courses.c.name).where(
            courses.c.owner == user.id)) if len(key := search_key(row.name)) >= 3 and key in filename]
        if candidates:
            longest = max(length for length, course_key in candidates)
            choices = [course_key for length, course_key in candidates if length == longest]
            if len(choices) == 1:
                course = choices[0]
    asset = Asset(
        id=str(upload_id or uuid4()),
        owner=user.id,
        name=name,
        size=0,
        course_id=course,
        lesson_id=lesson,
    )
    if upload_id:
        saved = completed_upload(db, asset, declared_size, inferred_course=inferred_course)
        if saved:
            return asset_view(db, saved)
    staged = store / f".upload-{uuid4().hex}.part"
    try:
        with staged.open("xb") as output:
            async for chunk in request.stream():
                asset.size += len(chunk)
                if asset.size > limit:
                    raise HTTPException(413, "文件上限为 64 MiB")
                output.write(chunk)
            output.flush()
            os.fsync(output.fileno())
        db.add(asset)
        try:
            # Reserve the unique ID before publishing the bytes. An older retry
            # can recover an unindexed file left behind by an interrupted commit.
            db.flush()
        except IntegrityError:
            db.rollback()
            saved = completed_upload(db, asset, declared_size, inferred_course=inferred_course) if upload_id else None
            if saved:
                return asset_view(db, saved)
            raise
        staged.replace(store / asset.id)
        from .agent_knowledge import automatic_index
        automatic_index(db, asset)
        from .library_index import enqueue
        enqueue(db, asset)
        db.commit()
    finally:
        staged.unlink(missing_ok=True)
    return asset_view(db, asset)


class FileAssignment(BaseModel):
    course_id: UUID | None = None
    lesson_id: UUID | None = None


@app.patch("/api/files/{asset_id}/assignment")
def assign_file(asset_id: UUID, body: FileAssignment, user: Principal, db: Db):
    asset = db.scalar(
        select(Asset)
        .where(Asset.id == str(asset_id), Asset.owner == user.id)
        .with_for_update()
    )
    if not asset:
        raise HTTPException(404, "文件不存在")
    asset.course_id, asset.lesson_id = file_assignment(
        db, user.id, body.course_id, body.lesson_id
    )
    from .agent_knowledge import automatic_index
    automatic_index(db, asset)
    db.commit()
    return asset_view(db, asset)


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


@app.get("/api/files/{asset_id}/image")
def image_file(asset_id: UUID, user: Principal, db: Db):
    asset = db.scalar(select(Asset).where(Asset.id == str(asset_id), Asset.owner == user.id))
    if not asset:
        raise HTTPException(404, "文件不存在")
    path = store / asset.id
    from .photo_text import photo_mime
    mime = photo_mime(path)
    if not mime:
        raise HTTPException(415, "不支持的图片格式")
    return FileResponse(path, media_type=mime)


@app.delete("/api/files/{asset_id}", status_code=204)
def remove_file(asset_id: UUID, user: Principal, db: Db):
    key = str(asset_id)
    asset = db.scalar(select(Asset).where(Asset.id == key, Asset.owner == user.id))
    if not asset:
        raise HTTPException(404, "文件不存在")
    from .classroom_schema import lessons as lesson_table
    from .workspace_schema import materials as material_table

    db.execute(
        lesson_table.update()
        .where(lesson_table.c.owner == user.id, lesson_table.c.material_id == key)
        .values(material_id=None)
    )
    db.execute(
        material_table.delete().where(
            material_table.c.owner == user.id, material_table.c.asset_id == key
        )
    )
    db.delete(asset)
    db.commit()
    (store / key).unlink(missing_ok=True)
    return Response(status_code=204)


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
