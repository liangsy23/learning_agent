"""Owned document collections; indexing and retrieval stay in real DeepTutor."""
import asyncio
import contextlib
import hashlib
import os
import re
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from .agent_knowledge_schema import knowledge
from .agent_store import now_ms, fingerprint_for
from .auth import Db, Principal
from .db import Asset, Binding, sessions
from .classroom_schema import courses
from .workspace import binding, asset_for

router = APIRouter(prefix="/api/agent/knowledge", tags=["agent"])


class CollectionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    title: str = Field(min_length=1, max_length=160)
    asset_ids: list[UUID] = Field(min_length=1, max_length=100)


def owned_collection(db, owner, key):
    row = db.execute(select(knowledge).where(knowledge.c.id == str(key), knowledge.c.owner == owner)).mappings().first()
    if not row:
        raise HTTPException(404, "学习资料不存在")
    return row


def available(db, owner, row):
    # A deleted source cannot silently remain accessible through an old index.
    ids = [a["id"] for a in row["assets"]]
    count = len(list(db.execute(select(Asset.id).where(Asset.owner == owner, Asset.id.in_(ids))).scalars()))
    return count == len(ids) and binding(db, owner).deeptutor == row["origin"]


def collection_view(db, owner, row):
    value = {k: row[k] for k in ("id", "title", "state", "error", "progress", "updated", "assets")}
    if not available(db, owner, row):
        value.update(state="outdated", error="原资料或服务已改变，请重新准备学习资料")
    return value


@router.get("")
def list_collections(user: Principal, db: Db):
    return [collection_view(db, user.id, row) for row in db.execute(select(knowledge).where(
        knowledge.c.owner == user.id, ~knowledge.c.native_name.startswith("alan-file-", autoescape=True)
    ).order_by(knowledge.c.updated.desc())).mappings()]


@router.post("", status_code=202)
def create_collection(body: CollectionInput, user: Principal, db: Db):
    assets = [asset_for(db, user.id, key) for key in dict.fromkeys(body.asset_ids)]
    if sum(a.size for a in assets) > 256 * 1024 * 1024:
        raise HTTPException(413, "这批资料超过 256 MiB，请分批添加")
    fingerprint = fingerprint_for(body.id, body.model_dump(mode="json"))
    prior = db.execute(select(knowledge).where(knowledge.c.id == str(body.id))).mappings().first()
    if prior:
        prior = owned_collection(db, user.id, body.id)
        if prior.fingerprint != fingerprint:
            raise HTTPException(409, "这个提交标识已用于其他资料")
        return collection_view(db, user.id, prior)
    stamp = now_ms()
    db.execute(insert(knowledge).values(id=str(body.id), owner=user.id, title=body.title,
        origin=binding(db, user.id).deeptutor, native_name="alan-" + user.id + "-" + str(body.id),
        native_id=None, assets=[{"id": a.id, "name": a.name, "size": a.size} for a in assets],
        fingerprint=fingerprint, state="queued", error="", progress={}, task_id=None,
        created=stamp, updated=stamp, lease=None, lease_until=0).on_conflict_do_nothing())
    row = owned_collection(db, user.id, body.id)
    if row.fingerprint != fingerprint:
        raise HTTPException(409, "这个提交标识已用于其他资料")
    db.commit()
    return collection_view(db, user.id, row)


def search_key(text):
    return re.sub(r"[^a-z0-9\u3400-\u9fff]", "", text.casefold())


def automatic_index(db, asset, *, prioritize=False):
    """Each file has an independent index. Moving it keeps the index; deleting it revokes access."""
    if (asset.internal_snapshot or not asset.size
            or Path(asset.name).suffix.lower() not in {".pdf", ".md", ".txt", ".docx", ".pptx"}):
        return None
    bound = db.get(Binding, asset.owner)
    if not bound:
        return None
    origin = bound.deeptutor
    key = str(uuid5(NAMESPACE_URL, f"alan-file:{origin}:{asset.owner}:{asset.id}"))
    stamp = now_ms()
    db.execute(insert(knowledge).values(
        id=key, owner=asset.owner, origin=origin, native_name="alan-file-" + key,
        title=asset.name[:160], assets=[{"id": asset.id, "name": asset.name, "size": asset.size}],
        fingerprint=fingerprint_for(key, {"asset": asset.id, "origin": origin}), state="queued",
        error="", progress={}, created=stamp, updated=stamp, lease_until=0,
    ).on_conflict_do_nothing())
    if prioritize:
        db.execute(update(knowledge).where(knowledge.c.id == key, knowledge.c.state == "failed",
            knowledge.c.updated < stamp - 15 * 60_000).values(state="queued", error="", lease=None, lease_until=0, updated=stamp))
    return key


def mentioned_course(db, owner, text):
    from .course_match import infer_course
    return infer_course({row.id: {"course": row.name} for row in db.execute(
        select(courses.c.id, courses.c.name).where(courses.c.owner == owner))}, text)


def named_page(db, owner, body):
    from .library_index import PAGED
    if body.attachment_ids:
        if len(body.attachment_ids) != 1:
            return None
        candidate = asset_for(db, owner, body.attachment_ids[0])
    else:
        matches, _, _ = automatic_sources(db, owner, body.text, body.source)
        if len(matches) != 1 or search_key(Path(matches[0].name).stem) not in search_key(body.text):
            return None
        candidate = matches[0]
    if (candidate.internal_snapshot or Path(candidate.name).suffix.lower() not in PAGED or
            (body.source and body.source.course_id and candidate.course_id != str(body.source.course_id))):
        return None
    return candidate


def automatic_sources(db, owner, text, source):
    """Return fallback assets, a clarification, and the allowed page search scope.

    Full filenames take precedence over stem matches. An explicit comparison
    must retain all named files, and never silently disambiguate duplicates.
    """
    if source and (source.asset_id or source.recording_id):
        return [], None, None
    if re.search(r"(?:别|不要|不用|不需要|不必|无需)(?:再|去)?(?:参考|根据|用|看|查|读|按|搜)?"
                 r"(?:我的|老师的|课程|这门课的)?(?:课件|讲义|资料|教材|[Pp][Pp][Tt])", text):
        return [], None, None
    course_id = str(source.course_id) if source and source.course_id else mentioned_course(db, owner, text)
    files = list(db.scalars(select(Asset).where(Asset.owner == owner, Asset.internal_snapshot.is_(False))
                            .order_by(Asset.name, Asset.id)))
    folded = text.casefold()
    # Match the longest name at each occurrence, not the longest one in the
    # whole question. For example a.pdf is also a suffix of data.pdf.
    exact = {}
    for asset in files:
        name = asset.name.casefold()
        if Path(name).suffix in {".pdf", ".ppt", ".pptx", ".docx", ".md", ".txt", ".csv"} and name in folded:
            exact.setdefault(name, []).append(asset)
    if exact:
        pattern = "|".join(map(re.escape, sorted(exact, key=len, reverse=True)))
        names = list(dict.fromkeys(re.findall(pattern, folded)))
        selected = []
        for name in names:
            choices = [a for a in exact[name] if not course_id or a.course_id == course_id]
            if not choices:
                return [], "这门课下没有找到指定文件。请核对课程，或从资料库打开那一份。", None
            if len(choices) != 1:
                return [], "有几份同名资料，请告诉我课程，或在资料库里点开你要问的那一份。", None
            selected.append(choices[0])
        if len(selected) > 5:
            return [], "本次点名超过五份文件，请分批对照。", None
        if len(selected) > 1:
            return selected, None, None
        asset = selected[0]
        return selected, None, dict(course_id=asset.course_id, asset_id=asset.id) if asset.course_id else None
    query = search_key(text)
    named = []
    for asset in files:
        stem = search_key(Path(asset.name).stem)
        full = search_key(asset.name)
        # Numeric names may coincide with pages or problem numbers. Require the
        # extension, or an explicit filename boundary for compound names.
        numeric_reference = len(stem) >= 3 and re.search(
            r"(?<![\d(])" + re.escape(Path(asset.name).stem) + r"(?![\d)])", text)
        if full and full in query or len(stem) >= 3 and (not stem.isdecimal() and stem in query or numeric_reference):
            named.append((len(stem), asset))
    if named:
        longest = max(length for length, asset in named)
        matches = [asset for length, asset in named if length == longest]
        if course_id:
            matches = [asset for asset in matches if asset.course_id == course_id]
            if not matches:
                return [], "这门课下没有找到指定文件。请核对课程，或从资料库打开那一份。", None
        if len(matches) == 1:
            asset = matches[0]
            scope = dict(course_id=asset.course_id, asset_id=asset.id) if asset.course_id else None
            return matches, None, scope
        return [], "有几份同名资料，请告诉我课程，或在资料库里点开你要问的那一份。", None

    if not course_id:
        return [], None, None
    fallback = [a for a in files if a.course_id == course_id
                and Path(a.name).suffix.lower() in {".pdf", ".md", ".txt", ".docx", ".pptx", ".ppt"}][:6]
    return fallback, None, dict(course_id=course_id)


def selected_collections(db, owner, keys):
    rows = [owned_collection(db, owner, key) for key in dict.fromkeys(keys)]
    if any(r.state != "ready" or not available(db, owner, r) for r in rows):
        raise HTTPException(409, "所选学习资料还不能检索，请查看准备状态")
    return rows


def claim():
    with sessions.begin() as db:
        row = db.execute(select(knowledge).where(knowledge.c.state.in_(("queued", "indexing")), knowledge.c.lease_until < now_ms()).order_by(knowledge.c.native_name.startswith('alan-file-', autoescape=True), knowledge.c.created).with_for_update(skip_locked=True).limit(1)).mappings().first()
        if not row:
            return None
        lease = str(uuid4())
        db.execute(update(knowledge).where(knowledge.c.id == row.id).values(state="indexing", lease=lease, lease_until=now_ms()+30000, updated=now_ms()))
        return dict(row), lease


def persist(key, lease, **values):
    values.setdefault("lease_until", now_ms()+30000)
    with sessions.begin() as db:
        return db.execute(update(knowledge).where(knowledge.c.id == key, knowledge.c.lease == lease).values(updated=now_ms(), **values)).rowcount == 1


async def index_collection(row, lease):
    key, origin, name = row["id"], row["origin"], row["native_name"]
    async def heartbeat():
        while True:
            await asyncio.sleep(8)
            if not persist(key, lease):
                return
    beat = asyncio.create_task(heartbeat())
    try:
        with sessions() as db:
            if not available(db, row["owner"], row):
                raise ValueError("原资料或服务已改变，请重新准备")
        async with httpx.AsyncClient(base_url=origin, trust_env=False, timeout=120) as client:
            known = await client.get("/api/knowledge-bases/" + name)
            if known.status_code == 404:
                # The deterministic native name is the creation identity. A
                # recovered worker first reads it instead of duplicating a KB.
                with contextlib.ExitStack() as stack:
                    files, manifest, names = [], [], set()
                    for index, asset in enumerate(row["assets"]):
                        path = Path(os.environ["FILE_ROOT"]) / asset["id"]
                        with path.open("rb") as handle:
                            digest = hashlib.file_digest(handle, "sha256").hexdigest()
                        filename = asset["name"]
                        if filename in names:
                            filename = str(index+1) + "-" + filename
                        names.add(filename)
                        files.append(("files", (filename, stack.enter_context(path.open("rb")), "application/octet-stream")))
                        manifest.append({**asset, "sha256": digest})
                    if not persist(key, lease, assets=manifest):
                        return
                    created = await client.post("/api/knowledge-bases", data={"name": name, "rag_provider": "llamaindex"}, files=files)
                    created.raise_for_status()
                    payload = created.json()
                    if not persist(key, lease, task_id=payload.get("task_id"), native_id=payload.get("id")):
                        return
            else:
                known.raise_for_status()
                detail = known.json()
                if detail.get("status") in {"error", "failed"}:
                    retried = await client.post("/api/knowledge-bases/" + name + "/retry")
                    if retried.status_code != 409:
                        retried.raise_for_status()
                    if not persist(key, lease, task_id=(retried.json() or {}).get("task_id")):
                        return
            for _ in range(1200):
                with sessions() as db:
                    if not available(db, row["owner"], row):
                        raise ValueError("原资料或服务已改变，已停止提供检索")
                response = await client.get("/api/knowledge-bases/" + name)
                response.raise_for_status()
                detail = response.json()
                state, stats = detail.get("status"), detail.get("statistics") or {}
                if state == "ready" and stats.get("rag_initialized") and not stats.get("needs_reindex"):
                    if stats.get("raw_documents") != len(row["assets"]):
                        raise ValueError("实际索引的资料数量不一致，请核对后重新准备")
                    persist(key, lease, state="ready", native_id=detail.get("id") or name, error="", progress={"percent": 100}, lease_until=0)
                    return
                progress = await client.get("/api/knowledge-bases/" + name + "/progress")
                progress.raise_for_status()
                value = progress.json()
                if state in ("error", "failed") or value.get("stage") in ("error", "failed"):
                    raise ValueError("资料准备未完成，请检查上游索引和 Embedding 配置")
                if not persist(key, lease, progress={"percent": value.get("progress_percent", 0), "current": value.get("current", 0), "total": value.get("total", 0)}):
                    return
                await asyncio.sleep(1)
            raise ValueError("资料准备超过等待时间，原生记录已保留")
    except Exception as error:
        # Keep error details in server logs; do not leak private upstream URLs.
        import logging
        logging.getLogger("learning.knowledge").warning("index failed key=%s type=%s", key, type(error).__name__)
        persist(key, lease, state="failed", error=str(error)[:300] if isinstance(error, ValueError) else "资料暂时无法准备，请检查上游连接与索引配置", lease_until=0)
    finally:
        beat.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await beat


async def worker():
    while True:
        item = claim()
        if item:
            await index_collection(*item)
        else:
            await asyncio.sleep(1)


async def retrieve(row, query):
    key = os.getenv("DEEPTUTOR_BRIDGE_KEY", "")
    if not key:
        raise ValueError("服务端尚未配置学习检索连接")
    async with httpx.AsyncClient(base_url=row["origin"], trust_env=False, timeout=120) as client:
        response = await client.post("/internal/alan/rag", headers={"Authorization": "Bearer " + key}, json={"query": query, "knowledge": row["native_id"] or row["native_name"]})
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError("Invalid retrieval response")
        # PostgreSQL can store an escaped NUL in json but cannot query its fields.
        for field in ("answer", "content"):
            if data.get(field) is not None:
                if not isinstance(data[field], str):
                    raise ValueError("Invalid retrieved text")
                data[field] = data[field].replace("\x00", " ")
        return data
