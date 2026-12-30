"""Append one signed-off section to a student's note and undo just that section."""
from datetime import datetime, timezone
import os
from pathlib import Path
import re
from uuid import UUID, uuid4, uuid5, NAMESPACE_URL

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException

from .db import Base, Asset, Binding
from .auth import Principal, Db

router = APIRouter(prefix="/api/workspace")
entries = sa.Table(
    "note_additions", Base.metadata,
    sa.Column("id", sa.String(36), primary_key=True),
    sa.Column("owner", sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    sa.Column("fingerprint", sa.String(64), nullable=False),
    sa.Column("note_id", sa.String(36), nullable=False),
    sa.Column("title", sa.String(200), nullable=False),
    sa.Column("section", sa.Text, nullable=False),
    sa.Column("source", sa.JSON, nullable=False),
    sa.Column("state", sa.String(20), nullable=False),
    sa.Column("created", sa.DateTime(timezone=True), nullable=False),
    sa.Index("ix_note_additions_owner", "owner", "note_id", "created"),
)


def identifier(owner, operation):
    return str(uuid5(NAMESPACE_URL, "alan/append/" + owner + "/" + str(operation)))


def summary(row, content=None):
    return dict(id=row.id, note_id=row.note_id, title=row.title, source=row.source,
                state=row.state, created=row.created.isoformat(),
                intact=content is None or content.count(row.section) == 1)


def for_note(db, owner, key, content):
    rows = db.execute(sa.select(entries).where(
        entries.c.note_id == str(key), entries.c.owner == owner,
        entries.c.state.in_(["applied", "prepared"])).order_by(entries.c.created.desc())).mappings()
    return [summary(row, content) for row in rows
            if row.state == "applied" or row.section in content]


def get(db, owner, operation, fingerprint):
    key = identifier(owner, operation)
    row = db.execute(sa.select(entries).where(entries.c.owner == owner, entries.c.id == key)).mappings().first()
    if row and row.fingerprint != fingerprint:
        raise HTTPException(409, "这条请求对应另一段内容，请重新发送。")
    return row


def snapshot(db, owner, jpeg):
    key = str(uuid4())
    path = Path(os.environ["FILE_ROOT"]) / key
    with path.open("xb") as dest:
        dest.write(jpeg)
    db.add(Asset(id=key, owner=owner, name="提问时的作答.jpg", size=len(jpeg), internal_snapshot=True))
    return key, path


def title_key(name):
    return re.sub(r"[\s·《》【】._\-—]", "", name).replace("高等数学", "高数").casefold()


def append(db, owner, operation, fingerprint, title, section, source, *, jpeg=None, course_id=None, note_id=None):
    """Serialize destination resolution per student. A lost response must not duplicate a section."""
    from . import workspace as ws
    db.execute(sa.select(Binding.owner).where(Binding.owner == owner).with_for_update())
    old = get(db, owner, operation, fingerprint)
    if old:
        return resume(db, owner, old)
    title = title.strip()
    if not title or len(title) > 200 or not section.strip():
        raise HTTPException(422, "请说明这段内容要放入哪篇笔记。")
    candidates = [n for n in ws.note_list(db, owner)
                  if (n["id"] == str(note_id) if note_id else title_key(n["title"]) == title_key(title))
                  and (not course_id or n["source"].get("course_id") == str(course_id))]
    if len(candidates) > 1 or (note_id and not candidates):
        raise HTTPException(409, "没有找到唯一的目标笔记，请核对课程和笔记名称。")
    target = candidates[0] if candidates else {}
    title = target.get("title", title)
    source = dict(source)
    if target and jpeg is None:
        current = ws.upstream("GET", ws.document_url(ws.lookup(db, owner, target["id"], lock=True)))
        if section.strip() in current["content"]:
            raise HTTPException(409, "这段内容已经在笔记里了，原文没有改动。")
    if course_id:
        source["course_id"] = str(course_id)
    key = identifier(owner, operation)
    # Duplicate requests for a new title can arrive while its upstream creation is pending.
    pending = db.scalar(sa.select(entries.c.note_id).where(
        entries.c.owner == owner, entries.c.state == "prepared", entries.c.title == title,
        entries.c.source["course_id"].as_string().is_(None) if not course_id else
        entries.c.source["course_id"].as_string() == str(course_id)))
    note_id = target.get("id") or pending or str(uuid4())
    path = None
    try:
        if jpeg is not None:
            image, path = snapshot(db, owner, jpeg)
            source["image_id"] = image
            section = section.replace("{answer-image}", f"![提问时的作答](/api/files/{image}/image)", 1)
        if len(section) > 64000:
            raise HTTPException(422, "这段内容超过单篇笔记长度，请分段保存。")
        db.execute(entries.insert().values(
            id=key, owner=owner, note_id=note_id, fingerprint=fingerprint, title=title,
            section=section.strip(), state="prepared", source=source, created=datetime.now(timezone.utc)))
        db.commit()
    except Exception:
        db.rollback()
        if path:
            path.unlink(missing_ok=True)
        raise
    return resume(db, owner, get(db, owner, operation, fingerprint))


def resume(db, owner, entry):
    from . import workspace as ws
    row = db.execute(sa.select(entries).where(entries.c.owner == owner, entries.c.id == entry.id)
                     .with_for_update()).mappings().one()
    if row.state == "undone":
        raise HTTPException(409, "这次添加已撤销。如需重新添加，请重新发送。")
    if row.state == "applied":
        return summary(row)
    key = row.note_id
    if not db.scalar(sa.select(ws.notes.c.id).where(ws.notes.c.owner == owner, ws.notes.c.id == key)):
        doc = ws.create_note(db, owner, ws.NewNote(id=key, title=row.title, content=row.section,
                             source=ws.Source(course_id=row.source.get("course_id"))))
    else:
        note = ws.lookup(db, owner, key, lock=True)
        doc = ws.upstream("GET", ws.document_url(note))
    before = doc["content"]
    if row.section not in before:
        text = before + ("\n\n" if before else "") + row.section
        if len(text) > 64000:
            raise HTTPException(409, "这篇笔记已接近长度上限，请另选一篇笔记。")
        ws.edit(db, owner, key, ws.EditNote(title=doc["title"], content=text, revision=doc["revision"]))
    db.execute(entries.update().where(entries.c.id == row.id, entries.c.state == "prepared").values(state="applied"))
    db.commit()
    return {**summary(row), "state": "applied"}


@router.post("/note-additions/{key}/undo")
def undo(key: UUID, user: Principal, db: Db):
    from . import workspace as ws
    row = db.execute(sa.select(entries).where(entries.c.owner == user.id, entries.c.id == str(key))
                     .with_for_update()).mappings().first()
    if not row:
        raise HTTPException(404, "找不到这次添加。")
    note = ws.lookup(db, user.id, row.note_id, lock=True)
    doc = ws.upstream("GET", ws.document_url(note))
    if row.state != "undone":
        text = doc["content"]
        if text.count(row.section) != 1:
            raise HTTPException(409, "这段内容已被编辑、复制或移除。已保留笔记，请在原文核对。")
        start = text.index(row.section)
        end = start + len(row.section)
        if start >= 2 and text[start-2:start] == "\n\n":
            start -= 2
        elif start == 0 and text[end:end+2] == "\n\n":
            end += 2
        # Mark inside the same db transaction used by edit(). Never restore an old revision.
        db.execute(entries.update().where(entries.c.id == row.id).values(state="undone"))
        ws.edit(db, user.id, row.note_id, ws.EditNote(title=doc["title"], revision=doc["revision"],
                                                     content=text[:start] + text[end:]))
    return ws.get_note(UUID(row.note_id), user, db)


def applied_ids(db, owner, keys=None):
    """Only link to a student's own, still-live writing in the current notebook."""
    from . import workspace as ws
    e, n = entries.c, ws.notes.c
    query = sa.select(e.id).join_from(entries, ws.notes, sa.and_(e.note_id==n.id, e.owner==n.owner))
    query = query.where(e.owner==owner, n.origin==ws.binding(db,owner).deeptutor, e.state=="applied")
    if keys is not None:
        query = query.where(e.id.in_(keys))
    return set(db.scalars(query))
