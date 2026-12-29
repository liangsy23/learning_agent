"""Owned native visual artifacts, served in an isolated browser document."""
import os
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from sqlalchemy import select
from pydantic import BaseModel, Field
from .auth import Db, Principal
from .agent_schema import messages, runs
from .agent_store import owned_conversation
from .agent_native import public_products
from .agent_reports import report_document

router = APIRouter(prefix="/api/agent", tags=["agent"])
CSP = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; connect-src 'none'; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'; sandbox allow-scripts"


def owned_report(db, owner, conversation, message, *, lock=False):
    owned_conversation(db, owner, conversation)
    query = select(messages).where(messages.c.id == str(message), messages.c.conversation_id == str(conversation))
    row = db.execute(query.with_for_update() if lock else query).mappings().first()
    if not row or row.role != "assistant" or not any(p.get("research_report") is not None for p in row.data.get("products", [])):
        raise HTTPException(404, "研究报告不存在")
    return row


@router.get("/conversations/{conversation}/messages/{message}/report")
def report(conversation: UUID, message: UUID, user: Principal, db: Db, download: bool = False):
    row = owned_report(db, user.id, conversation, message)
    document = report_document(row.text)
    if not download:
        if row.run_id:
            from .research_policy import local_materials
            payload = db.scalar(select(runs.c.payload).where(runs.c.id == row.run_id,
                runs.c.owner == user.id, runs.c.conversation_id == str(conversation)))
            if payload and (materials := local_materials(payload)):
                # Never include these private targets in published or exported reports.
                document["private_materials"] = materials
        return document
    body = document["markdown"]
    if document["references"]:
        body += "\n\n## 参考资料\n\n" + "\n".join("- <" + r["url"] + ">" for r in document["references"])
    return Response(body, media_type="text/markdown", headers={"Content-Disposition": f'attachment; filename="alan-report-{message}.md"', "Cache-Control": "private, no-store"})


@router.get("/conversations/{conversation}/messages/{message}/visualizations/{index}")
def visualization(conversation: UUID, message: UUID, index: int, user: Principal, db: Db, download: bool = False):
    owned_conversation(db, user.id, conversation)
    row = db.execute(select(messages).where(messages.c.id == str(message), messages.c.conversation_id == str(conversation))).mappings().first()
    products = public_products([{"metadata": p} for p in row.data.get("products", [])]) if row else []
    visualizations = [p["visualization"] for p in products if p.get("visualization")]
    if index < 0 or index >= len(visualizations):
        raise HTTPException(404, "可视化成果不存在")
    value = visualizations[index]
    payload = value.get("payload") or {}
    if value.get("render_type") not in ("html", "svg") or not isinstance(payload.get("data"), str):
        raise HTTPException(415, "这种原生可视化格式暂未接入预览")
    body = payload["data"]
    if value["render_type"] == "svg":
        body = '<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><style>body{margin:0}svg{max-width:100%;height:auto}</style></head><body>' + body + '</body></html>'
    headers = {"Content-Security-Policy": CSP, "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="alan-visual-{message}.html"'
    return Response(body, media_type="text/html", headers=headers)


@router.get("/files/{asset_id}/interactive")
def interactive_file(asset_id: UUID, user: Principal, db: Db):
    """Serve only an owned standalone document, with no same-origin or network privileges."""
    from .workspace import asset_for
    asset = asset_for(db, user.id, asset_id)
    if Path(asset.name).suffix.lower() not in (".html", ".htm"):
        raise HTTPException(415, "请打开 HTML 交互文件")
    path = Path(os.environ["FILE_ROOT"]) / asset.id
    try:
        if path.stat().st_size > 8 * 1024 * 1024:
            raise HTTPException(413, "交互文件超过 8 MB，请下载后查看")
        body = path.read_bytes().decode("utf-8-sig")
    except (OSError, UnicodeError) as exc:
        raise HTTPException(422, "交互文件无法读取，请下载原件") from exc
    return Response(body, media_type="text/html", headers={
        "Content-Security-Policy": CSP, "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer", "Cache-Control": "private, no-store",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=(), clipboard-read=(), clipboard-write=()",
    })


class CollectionTarget(BaseModel):
    course_id: UUID | None = None
    visualization: int | None = Field(default=None, ge=0)


@router.post("/conversations/{conversation}/messages/{message}/collect")
def collect(conversation: UUID, message: UUID, body: CollectionTarget, user: Principal, db: Db):
    from .workspace import NewNote, Source, create_note

    owned_conversation(db, user.id, conversation)
    row = db.execute(select(messages).where(
        messages.c.id == str(message), messages.c.conversation_id == str(conversation)
    )).mappings().first()
    if not row or row.role != "assistant":
        raise HTTPException(404, "学习成果不存在")
    context = db.scalar(select(runs.c.payload).where(runs.c.id == row.run_id, runs.c.owner == user.id)) or {}
    course_id = body.course_id or (context.get("source") or {}).get("course_id")
    base = f"/api/agent/conversations/{conversation}/messages/{message}"
    if body.visualization is not None:
        products = public_products([{"metadata": value} for value in row.data.get("products", [])])
        visuals = [product["visualization"] for product in products if product.get("visualization")]
        if body.visualization >= len(visuals):
            raise HTTPException(404, "可视化成果不存在")
        title = visuals[body.visualization].get("presentation", {}).get("title") or "交互式学习图"
        content = f"[打开交互图]({base}/visualizations/{body.visualization})"
    elif any(product.get("research_report") is not None for product in row.data.get("products", [])):
        owned_report(db, user.id, conversation, message)
        document = report_document(row.text)
        title = document.get("title") or "研究报告"
        content = f"[下载完整研究报告]({base}/report?download=true)\n\n" + document["markdown"]
    else:
        if row.data.get("transfer_reviewed"):
            from .teaching_api import active
            from .agent_store import owned_run
            if not active(db, owned_run(db, user.id, row.run_id)):
                raise HTTPException(409, "该学习记录已更新，请重新选择")
        files = row.data.get("files", [])
        from .reply_style import reply_text
        content = reply_text(row.text, row.data)
        if files:
            from .workspace import asset_for
            for file in files:
                try:
                    asset = asset_for(db, user.id, file["id"])
                except HTTPException:
                    continue
                label = asset.name.replace("[", "").replace("]", "")
                preview = Path(label).suffix.lower() in (".html", ".htm")
                url = f"/api/agent/files/{asset.id}/interactive" if preview else f"/api/files/{asset.id}"
                content += f"\n\n[{label}]({url})"
        if not content.strip():
            raise HTTPException(422, "这条消息暂时没有可保存的正文")
        title = content.strip().splitlines()[0].strip("# *")[:48] or "学习笔记"
        # A new course selected in the composer must not create another copy.
        key = uuid5(NAMESPACE_URL, f"alan-answer:{user.id}:{message}")
        original = context.get("source") or {}
        source = Source(**{k: v for k,v in original.items() if k in Source.model_fields})
        snapshot = context.get("workspace_ref")
        if snapshot:
            from .workspace_context import resolve_ref
            manifest, asset = resolve_ref(db, user.id, snapshot)
            source = Source(course_id=asset.course_id, asset_id=asset.id, page=manifest["target"]["page"])
        elif not original:
            source = Source(course_id=course_id)
        return create_note(db, user.id, NewNote(id=key, title=title, content=content[:64000],
            snapshot_id=snapshot, source=source,
            activity_id=None if snapshot else row.data.get("study_receipt")), receipt=True)
    key = uuid5(NAMESPACE_URL, f"alan-collected:{user.id}:{message}:{body.visualization}:{course_id}")
    return create_note(db, user.id, NewNote(id=key, title=title[:200], content=content[:64000],
        source=Source(course_id=course_id)), receipt=True)
