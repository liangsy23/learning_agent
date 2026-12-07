"""Owned native visual artifacts, served in an isolated browser document."""
from uuid import UUID
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from sqlalchemy import select
from .auth import Db, Principal
from .agent_schema import messages
from .agent_store import owned_conversation
from .agent_native import public_products
from .agent_reports import report_document

router = APIRouter(prefix="/api/agent", tags=["agent"])
CSP = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; connect-src 'none'; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'; sandbox allow-scripts"


@router.get("/conversations/{conversation}/messages/{message}/report")
def report(conversation: UUID, message: UUID, user: Principal, db: Db, download: bool = False):
    owned_conversation(db, user.id, conversation)
    row = db.execute(select(messages).where(messages.c.id == str(message), messages.c.conversation_id == str(conversation))).mappings().first()
    if not row or not any(p.get("research_report") is not None for p in row.data.get("products", [])):
        raise HTTPException(404, "研究报告不存在")
    document = report_document(row.text)
    if not download:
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
