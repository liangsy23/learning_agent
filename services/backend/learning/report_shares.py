"""Per-recipient grants for a single report. The conversation stays private."""
import hashlib
import os
import re
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from .agent_products import owned_report
from .agent_reports import report_document
from .agent_schema import messages, runs
from .auth import Db, Principal
from .db import Asset, Base, User

shares = sa.Table("agent_report_shares", Base.metadata,
    sa.Column("id", sa.String(36), primary_key=True),
    sa.Column("message_id", sa.ForeignKey("agent_messages.id", ondelete="CASCADE"), nullable=False),
    sa.Column("recipient", sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    sa.UniqueConstraint("message_id", "recipient"))

revision_shares = sa.Table("agent_report_revision_shares", Base.metadata,
    sa.Column("id", sa.String(36), primary_key=True),
    sa.Column("message_id", sa.ForeignKey("agent_messages.id", ondelete="CASCADE"), nullable=False),
    sa.Column("file_id", sa.ForeignKey("assets.id", ondelete="CASCADE"), nullable=False),
    sa.Column("sha256", sa.String(64), nullable=False),
    sa.Column("recipient", sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    sa.UniqueConstraint("message_id", "file_id", "recipient"))

router = APIRouter(prefix="/api/agent", tags=["agent"])
owner_path = "/conversations/{conversation}/messages/{message}/report/shares"


class Grant(BaseModel):
    name: str = Field(min_length=1, max_length=80)


def snapshot(file_id, digest):
    try:
        content = (Path(os.environ["FILE_ROOT"]) / str(UUID(file_id))).read_bytes()
        if hashlib.sha256(content).hexdigest() == digest:
            return content.decode("utf-8-sig")
    except (OSError, UnicodeError, ValueError, TypeError):
        pass
    return None


def revision_files(db, owner, report):
    """Only assistant-created Markdown versions attached to this specific report."""
    after = db.execute(sa.select(messages.c.data, runs.c.text.label("request")).select_from(
        messages.outerjoin(runs, messages.c.run_id == runs.c.id)).where(
            messages.c.conversation_id == report.conversation_id,
            messages.c.ordinal > report.ordinal, messages.c.role == "assistant").order_by(messages.c.ordinal))
    found = {}
    for data, task in after:
        if any("research_report" in p for p in data.get("products", [])):
            break
        files = data.get("files") or []
        if not files or not task or not re.search(r"报告|report", task, re.I):
            continue
        if not re.search(r"修订|修正|更正|更新|改写|重写|新版|复核|revision|revis[ei]|updat", task, re.I):
            continue
        for item in files:
            name = item.get("name") or ""
            if not name.lower().endswith((".md", ".markdown")) or item.get("id") in found:
                continue
            asset = db.scalar(sa.select(Asset).where(Asset.id == item["id"], Asset.owner == owner,
                Asset.name == name, Asset.internal_snapshot.is_(False)))
            if asset is None:
                continue
            body = snapshot(asset.id, item.get("sha256"))
            if not body:
                continue
            title = report_document(body)["title"]
            if name not in task and not re.search(r"修订|修正|复核|修订稿|修正版|新版|revis", title, re.I):
                continue
            found[asset.id] = {"file_id":asset.id, "name":title, "sha256":item["sha256"]}
    return found


@router.get("/conversations/{conversation}/messages/{message}/report/versions")
def versions(conversation: UUID, message: UUID, user: Principal, db: Db):
    report = owned_report(db, user.id, conversation, message)
    original = {"file_id":None, "name":"原报告", "sha256":hashlib.sha256(report.text.encode()).hexdigest()}
    return [original, *revision_files(db,user.id,report).values()]


@router.get("/conversations/{conversation}/messages/{message}/report/versions/{file_id}")
def preview_revision(conversation: UUID, message: UUID, file_id: UUID, user: Principal, db: Db, response: Response):
    report = owned_report(db, user.id, conversation, message)
    _, binding = grant_target(db, user.id, report, file_id)
    text = snapshot(binding["file_id"], binding["sha256"])
    if text is None:
        raise HTTPException(404, "此版本的修订稿已不可读")
    response.headers["Cache-Control"] = "private, no-store"
    return report_document(text)


def grant_target(db, owner, report, file_id):
    if file_id is None:
        return shares, {"message_id":report.id}
    match = revision_files(db, owner, report).get(str(file_id))
    if not match:
        raise HTTPException(404, "这份修订稿不属于当前报告")
    return revision_shares, {"message_id":report.id, "file_id":match["file_id"], "sha256":match["sha256"]}


@router.get(owner_path)
def recipients(conversation: UUID, message: UUID, user: Principal, db: Db, file_id: UUID | None = None):
    report = owned_report(db, user.id, conversation, message)
    grants, match = grant_target(db, user.id, report, file_id)
    rows = db.execute(sa.select(grants.c.id, User.name).select_from(grants).filter_by(**match)
                      .join(User, User.id == grants.c.recipient).order_by(User.name))
    return [dict(r) for r in rows.mappings()]


@router.post(owner_path)
def grant(conversation: UUID, message: UUID, body: Grant, user: Principal, db: Db, file_id: UUID | None = None):
    report = owned_report(db, user.id, conversation, message, lock=True)
    grants, match = grant_target(db, user.id, report, file_id)
    recipient = db.scalar(sa.select(User).where(User.name == body.name.strip()))
    if recipient is None:
        raise HTTPException(404, "未找到这个学习账号")
    if recipient.id == user.id:
        raise HTTPException(422, "你已经可以阅读这份报告")
    match["recipient"] = recipient.id
    db.execute(insert(grants).values(id=str(uuid4()), **match).on_conflict_do_nothing())
    key = db.scalar(sa.select(grants.c.id).filter_by(**match))
    result = {"id": key, "name": recipient.name}
    db.commit()
    return result


@router.delete(owner_path + "/{grant_id}", status_code=204)
def revoke(conversation: UUID, message: UUID, grant_id: UUID, user: Principal, db: Db, file_id: UUID | None = None):
    owned_report(db, user.id, conversation, message, lock=True)
    grants = shares if file_id is None else revision_shares
    stmt = grants.delete().where(grants.c.message_id == str(message), grants.c.id == str(grant_id))
    if file_id is not None:
        stmt = stmt.where(grants.c.file_id == str(file_id))
    db.execute(stmt)
    db.commit()
    return Response(status_code=204)


@router.get("/shared-reports/{grant_id}")
def read_shared(grant_id: UUID, user: Principal, db: Db, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    revision = db.execute(sa.select(revision_shares.c.file_id, revision_shares.c.sha256)
                          .join(Asset, Asset.id == revision_shares.c.file_id).where(
                              revision_shares.c.id == str(grant_id), revision_shares.c.recipient == user.id,
                              Asset.internal_snapshot.is_(False))).first()
    if revision:
        text = snapshot(revision.file_id, revision.sha256)
        if text is None:
            raise HTTPException(404, "此版本的修订稿已不可读")
        return report_document(text)
    row = db.execute(sa.select(messages.c.text, messages.c.data).select_from(shares)
                     .join(messages, messages.c.id == shares.c.message_id)
                     .where(shares.c.id == str(grant_id), shares.c.recipient == user.id)).first()
    metadata = next((p["research_report"] for p in row.data.get("products", [])
                     if p.get("research_report") is not None), None) if row else None
    if metadata is None:
        raise HTTPException(404, "这份报告尚未分享给当前账号，或分享已撤回")
    document = report_document(row.text)
    if metadata.get("partial"):
        document["partial"] = True
    return document
