"""Immutable reader locators. Reauthorize before use, never read the live viewport."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from typing import Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from .agent_schema import conversations, events, messages, workspace_snapshots as snapshots
from .db import Asset

_pdf_slots = threading.BoundedSemaphore(2)
TURN_FIELDS = ("workspace_ref", "quoted_message_id", "help_level", "reasoning_effort", "method", "method_state", "line_state", "exam_ref")


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Material(Input):
    kind: Literal["material"]
    id: UUID
    page: int = Field(ge=1, strict=True)
    revision: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


class PageStroke(Input):
    tool: Literal["pen", "arrow", "erase"]
    color: str = Field(default="#1749ae", pattern=r"^#[0-9A-Fa-f]{6}$")
    width: float = Field(default=.0034, gt=0, le=.12)
    points: list[tuple[float, float]] = Field(min_length=1, max_length=4096)

    @model_validator(mode="after")
    def unit_page(self):
        if any(min(p) < 0 or max(p) > 1 for p in self.points):
            raise ValueError("笔迹超出原页范围")
        return self


class Selection(Input):
    page_context: Literal[True] | None = None
    display_space: Literal[True] | None = None
    ink: list[PageStroke] | None = Field(default=None, max_length=600)
    kind: Literal["text", "region"]
    text: str | None = Field(default=None, max_length=2000)
    rects: list[tuple[float, float, float, float]] = Field(default_factory=list, max_length=64)

    @model_validator(mode="after")
    def valid(self):
        if self.page_context and (self.kind != "region" or len(self.rects) != 1):
            raise ValueError("只能为同一页上的单个框选附带全页")
        if self.ink and (not self.page_context or sum(len(s.points) for s in self.ink) > 32000):
            raise ValueError("请减少本页笔迹后重新框选")
        if not self.rects and (self.kind == "region" or not (self.text or "").strip()):
            raise ValueError("请选择文字或框出需要讲解的区域")
        for x, y, w, h in self.rects:
            if min(x, y) < 0 or min(w, h) <= 0 or x+w > 1.000001 or y+h > 1.000001:
                raise ValueError("选区超出原页范围")
        return self


class SnapshotInput(Input):
    view_id: str = Field(min_length=1, max_length=128, pattern=r"^[\w.:-]+$")
    focus_epoch: int = Field(ge=0, le=2**53 - 1, strict=True)
    target: Material
    selection: Selection | None = None


class ActionAck(Input):
    view_id: str = Field(min_length=1, max_length=128)
    status: Literal["applied", "deferred", "rejected", "failed"]
    revision: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


def revision(asset):
    try:
        with (Path(os.environ["FILE_ROOT"]) / asset.id).open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()
    except OSError as exc:
        raise HTTPException(404, "原件不可用，请重新上传资料") from exc


def _read(db, asset, manifest, visual=False, *, needle=""):
    from .workspace import binding, read_page, slide_pdf
    target = manifest["target"]
    selection = manifest.get("selection") or {}
    rects = selection.get("rects", [])
    suffix = Path(asset.name).suffix.lower()
    if suffix in (".txt", ".md"):
        if rects:
            raise HTTPException(422, "文本资料请直接选择文字")
        details = read_page(db, asset.owner, asset.id, target["page"])
        text = details["text"]
        return {"text": text, "pages": details["pages"],
                "page_signature": hashlib.sha256(text.encode()).hexdigest()}
    if suffix not in (".pdf", ".ppt", ".pptx"):
        raise HTTPException(415, "请在课件或文本文档中引用原页")
    if not _pdf_slots.acquire(timeout=2):
        raise HTTPException(503, "正在读取其他课件，稍后可以重试")
    try:
        slides = suffix != ".pdf"
        if slides:
            data = slide_pdf(binding(db, asset.owner).deeptutor, asset, db)
        else:
            data = (Path(os.environ["FILE_ROOT"]) / asset.id).read_bytes()
            if hashlib.sha256(data).hexdigest() != target["revision"]:
                raise HTTPException(409, "原件版本已变更，请重新选择")
        options = {"number": target["page"], "rects": rects, "visual": visual, "slides": slides}
        if needle:
            options.update(needle=needle[:490])
        if selection.get("display_space"):
            options.update(display_space=True)
        if visual and selection.get("page_context"):
            options.update(page_context=True, ink=selection.get("ink") or [])
        result = subprocess.run([sys.executable, "-m", "learning.workspace_pdf"],
            input=json.dumps(options).encode() + b"\n" + data, capture_output=True, timeout=12, check=True)
        detail = json.loads(result.stdout)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        raise HTTPException(422, "暂时无法读取课件原页，请检查文件或重试") from exc
    finally:
        _pdf_slots.release()
    if detail.get("error") == "page":
        raise HTTPException(422, "页码超出资料范围")
    return detail


def _excerpt(page, hint):
    # Recover the original characters, ignoring only differences in spacing
    # between PDF.js and PDFium. Never use a client-supplied string as evidence.
    positions = [i for i, char in enumerate(page) if not char.isspace()]
    needle = "".join(hint.split())
    start = "".join(page[i] for i in positions).find(needle)
    if not needle or start < 0:
        raise HTTPException(409, "未在原页找到所选文字，请重新选择或框选区域")
    return page[positions[start]:positions[start+len(needle)-1]+1][:2000]


def _public(key, manifest, title):
    out = {"snapshot_id": key, "workspace_ref": key, "title": title,
           **{k: manifest[k] for k in ("target", "view_id", "focus_epoch", "rotation") if k in manifest}}
    if manifest.get("selection"):
        out["selection"] = {k: v for k, v in manifest["selection"].items() if k != "ink"}
        if manifest["selection"].get("ink"):
            out["ink_count"] = len(manifest["selection"]["ink"])
    return out


def capture(db, owner, body):
    from .workspace import asset_for
    asset = asset_for(db, owner, body.target.id)
    version = revision(asset)
    if body.target.revision and body.target.revision != version:
        raise HTTPException(409, "原件版本已变更，请重新选择")
    manifest = body.model_dump(mode="json", exclude_none=True)
    manifest["target"]["revision"] = version
    manifest["course_id"] = asset.course_id
    page = _read(db, asset, manifest)
    if page.get("page_signature"):
        manifest["page_signature"] = page["page_signature"]
    if selection := manifest.get("selection"):
        rotation = page.get("rotation", 0)
        if rotation:
            manifest["rotation"] = rotation
        if selection.pop("display_space", None) and "original_rects" in page:
            selection["rects"] = page["original_rects"]
            for stroke in selection.get("ink") or ():
                def transform(x, y):
                    return {90: (y, 1-x), 180: (1-x, 1-y), 270: (1-y, x)}.get(rotation, (x, y))
                stroke["points"] = [transform(*point) for point in stroke["points"]]
                if rotation in (90, 270):
                    stroke["width"] *= page["aspect"]
        hint = selection.pop("text", None)
        if selection["kind"] == "text" and hint:
            selection["text"] = _excerpt(page["selected"] if selection["rects"] else page["text"], hint)
        elif page.get("selected"):
            selection["text"] = page["selected"]
    # Identical retries from this view retain a stable reference, allowing the
    # original turn UUID to survive a lost response even before the first send.
    key = str(uuid5(NAMESPACE_URL, json.dumps([owner, manifest], sort_keys=True, ensure_ascii=False)))
    db.execute(insert(snapshots).values(id=key, owner=owner, asset_id=asset.id, manifest=manifest,
        created=time.time_ns() // 1_000_000).on_conflict_do_nothing(index_elements=[snapshots.c.id]))
    return _public(key, manifest, asset.name)


def _available(owner, keys):
    return select(snapshots.c.id, snapshots.c.manifest, Asset).join(
        Asset, Asset.id == snapshots.c.asset_id
    ).where(snapshots.c.id.in_(keys), snapshots.c.owner == owner, Asset.owner == owner,
            ~Asset.internal_snapshot)


def resolve_ref(db, owner, key):
    saved = db.execute(_available(owner, [str(key)])).first()
    if not saved:
        raise HTTPException(404, "原引用已删除或不再可用")
    _, manifest, asset = saved
    if asset.course_id != manifest["course_id"] or revision(asset) != manifest["target"]["revision"]:
        raise HTTPException(409, "资料版本或所属课程已改变，请重新选择")
    return manifest, asset


def reopen(db, owner, key):
    manifest, asset = resolve_ref(db, owner, key)
    return _public(str(key), manifest, asset.name)


def project(db, owner, items):
    """Batch-load only references whose source is still visible to the caller."""
    from .workspace_schema import notes
    note_ids = {ctx["note_id"] for item in items
                if (ctx := item["data"].get("context")) and ctx.get("note_id")}
    if note_ids:
        available = set(db.scalars(select(notes.c.id).where(notes.c.owner==owner, notes.c.id.in_(note_ids))))
        for item in items:
            ctx=item["data"].get("context") or {}
            if ctx.get("note_id") and ctx["note_id"] not in available:
                item["data"]={**item["data"],"context":{"workspace_unavailable":True}}
    refs = {ctx["workspace_ref"] for item in items
            if (ctx := item["data"].get("context")) and ctx.get("workspace_ref")}
    if not refs:
        return
    live = {key: _public(key, manifest, asset.name) for key, manifest, asset in db.execute(_available(owner, refs))
            if asset.course_id == manifest["course_id"]}
    receipts = {rid: data for rid, data in db.execute(select(events.c.run_id, events.c.data).where(
        events.c.kind == "workspace_action_ack", events.c.run_id.in_([item["run_id"] for item in items])))}
    for item in items:
        ctx = item["data"].get("context") or {}
        if key := ctx.get("workspace_ref"):
            ctx = dict(ctx)
            if key in live:
                ctx["workspace"] = live[key]
                if item["run_id"] in receipts:
                    ctx["workspace_receipt"] = receipts[item["run_id"]]
            else:
                ctx.pop("source", None)
                ctx["workspace_unavailable"] = True
            item["data"] = {**item["data"], "context": ctx}


def action_for(db, run):
    ref = run.payload["workspace_ref"]
    snapshot = db.execute(_available(run.owner, [ref])).first()
    if not snapshot or snapshot.manifest["course_id"] != snapshot.Asset.course_id:
        return None
    manifest = snapshot.manifest
    # A student-drawn PDF box is already visible when they ask. Reopening it
    # after the reply would move their page and look like a second selection.
    if (manifest.get("selection") or {}).get("page_context") and not run.payload.get("navigation"):
        return None
    origin = run.payload.get("navigation") or manifest
    return {**({"explicit":True} if run.payload.get("navigation") else {}), "run_id": run.id, "action_id": str(uuid5(NAMESPACE_URL, run.id + ":open:" + ref)),
            "view_id": origin["view_id"], "expected_focus_epoch": origin["focus_epoch"],
            "workspace_ref": ref, "op": "focus_region" if manifest.get("selection") else "open_page"}


def pending_action(db, run):
    if (run.cancel_requested or run.state != "completed" or not (run.payload.get("workspace_ref") or run.payload.get("destination"))
            or db.scalar(select(events.c.id).where(events.c.run_id == run.id, events.c.kind == "workspace_action_ack"))):
        return None
    if run.payload.get("destination"):
        from .chat_navigation import action as navigate, destination
        try:
            destination(db,run.owner,run.payload["destination"])
        except HTTPException:
            return None
        return navigate(run)
    action = action_for(db, run)
    if not action:
        return None
    try:
        snapshot = reopen(db, run.owner, action["workspace_ref"])
    except HTTPException:
        return None
    return {**action, **{k: snapshot[k] for k in ("selection", "target") if k in snapshot}}


def source_for(db, owner, key, source, scope):
    from .workspace import Source
    manifest, asset = resolve_ref(db, owner, key)
    target = manifest["target"]
    if (scope != "page" or (source and (
            str(source.asset_id) != asset.id or source.page != target["page"] or source.recording_id
            or source.link_id or source.segment or (source.course_id and str(source.course_id) != asset.course_id)))):
        raise HTTPException(409, "本次引用和所选资料或页码不一致，请重新选择")
    return Source(asset_id=asset.id, page=target["page"], course_id=asset.course_id)


def material_for_turn(db, run):
    from .attachment_material import bounded, material_budget
    manifest, asset = resolve_ref(db, run["owner"], run["payload"]["workspace_ref"])
    selection = manifest.get("selection")
    visual = run["engine"] == "qwenpaw" and (not selection or bool(selection.get("rects")))
    page = _read(db, asset, manifest, visual)
    if page.get("page_signature") != manifest.get("page_signature"):
        raise HTTPException(409, "资料页面已发生变化，请重新选择")
    target = manifest["target"]
    info = {"asset_id": asset.id, "name": asset.name, "course_id": asset.course_id,
            "page": target["page"], "revision": target["revision"], "pages": page["pages"]}
    if selection:
        info["selection"] = {k: v for k, v in selection.items() if k != "ink"}
        if selection.get("page_context") and page.get("jpeg"):
            info["selection"]["ink_count"] = len(selection.get("ink") or [])
            info["image_layout"] = ("左侧是当前整页，品红框圈出学生提问的位置。右侧重复显示框选处及周围的局部放大图。"
                                    "rects 是原页左上角为原点的框左、顶、宽、高占比。结合坐标轴、刻度、图题及笔迹回答。")
        if not selection.get("text") and not page.get("jpeg"):
            raise HTTPException(422, "所选区域没有可读文字，本入口无法读取图片，请改用图文对话")
    elif not page["text"].strip() and not page.get("jpeg"):
        raise HTTPException(422, "这一页没有可读文字，请改用图文对话或补充内容")
    if selection and selection.get("rects") and not visual:
        info["image_unavailable"] = "本入口只读取到选区内的文字，未收到图片"
    if page["text"]:
        limit = min(material_budget(), 4000) if selection else material_budget()
        info["excerpt"] = bounded(page["text"], limit)
        if len(page["text"]) > limit:
            info["truncated"] = True
    return info, page.get("jpeg")


def message_quote(db, owner, cid, mid):
    row = db.execute(select(messages).join(conversations, conversations.c.id == messages.c.conversation_id)
        .where(conversations.c.owner == owner, conversations.c.id == str(cid), messages.c.id == str(mid),
               messages.c.role.in_(("user", "assistant")))).mappings().first()
    if not row:
        raise HTTPException(404, "引用的消息不存在")
    if row.data.get("transfer_reviewed"):
        from .agent_store import owned_run
        from .teaching_api import active
        if not active(db, owned_run(db, owner, row.run_id)):
            raise HTTPException(409, "原消息已更新，请重新选择")
    from .reply_style import reply_text
    text = reply_text(row.text,row.data) if row.role=="assistant" else row.text
    quote = {"message_id": row.id, "role": row.role, "text": text[:12000], "truncated": len(text) > 12000}
    context = row.data.get("context") or {}
    state = context.get("method_state") or {}
    if state.get("kind") == "wave":
        from .workspace_methods import compute
        quote["original_trial"] = {**state, **compute(state)}
    return quote
