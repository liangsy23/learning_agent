"""Revisioned editable notebooks. IDs are scoped to the authenticated owner."""
from datetime import datetime, timezone
import hashlib
import json
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError

from .auth import Db, Principal
from .db import Base

router = APIRouter(prefix="/api/workbook/books")
books = sa.Table(
    "workbook_books", Base.metadata,
    sa.Column("owner", sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    sa.Column("id", sa.String(120), primary_key=True),
    sa.Column("name", sa.String(120), nullable=False),
    sa.Column("revision", sa.Integer, nullable=False),
    sa.Column("updated", sa.DateTime(timezone=True), nullable=False),
    sa.Column("content", sa.JSON, nullable=False),
)
writes = sa.Table(
    "workbook_writes", Base.metadata,
    sa.Column("owner", sa.String(36), primary_key=True),
    sa.Column("book", sa.String(120), primary_key=True),
    sa.Column("operation_id", sa.String(36), primary_key=True),
    sa.Column("fingerprint", sa.String(64), nullable=False),
    sa.Column("revision", sa.Integer, nullable=False),
    sa.ForeignKeyConstraint(["owner", "book"], ["workbook_books.owner", "workbook_books.id"], ondelete="CASCADE"),
)

Identifier = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,120}$")]
Number = Annotated[float, Field(allow_inf_nan=False)]


class Stroke(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: Identifier
    color: str = Field(pattern=r"^#[\da-fA-F]{6}([\da-fA-F]{2})?$")
    width: Number = Field(gt=0, le=200)
    points: list[list[Number]] = Field(min_length=1)
    mark: bool = False


class Sheet(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: Identifier
    strokes: list[Stroke]
    paper: str = Field(max_length=32)
    corrections: list[dict] | None = None


class Notebook(BaseModel):
    id: Identifier
    name: str = Field(min_length=1, max_length=120)
    pages: list[Sheet] = Field(min_length=1)
    at: int = Field(ge=0)
    updated: int = Field(ge=0)
    split: Number = Field(ge=0, le=100)
    sources: list[dict] = Field(default_factory=list)
    done: bool = False
    doneAt: int = 0
    courseId: str = Field(default="", max_length=120)
    assignment: dict = Field(default_factory=dict)
    derivedFrom: str = Field(default="", max_length=120)
    legacyId: str = Field(default="", max_length=256)


class Save(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Identifier
    revision: int = Field(ge=0, strict=True)
    operation_id: UUID
    book: Notebook


def conflict():
    return HTTPException(409, "revision_conflict")


@router.get("")
def list_books(user: Principal, db: Db):
    rows = db.execute(sa.select(books.c.id, books.c.revision, books.c.name, books.c.updated,
                               books.c.content["courseId"].as_string().label("courseId"),
                               books.c.content["assignment"]["number"].as_string().label("number"))
                      .where(books.c.owner == user.id).order_by(books.c.updated.desc())).mappings()
    return [dict(row) for row in rows]


@router.get("/{book_id}")
def read_book(book_id: Identifier, user: Principal, db: Db):
    row = db.execute(sa.select(books.c.revision, books.c.content).where(
        books.c.id == book_id, books.c.owner == user.id)).first()
    if not row:
        raise HTTPException(404, "找不到这本作业")
    return {"revision": row.revision, "book": row.content}


@router.put("/{book_id}")
def save_book(book_id: Identifier, body: Save, user: Principal, db: Db):
    return persist(book_id, body, user, db)


def persist(book_id, body, user, db, fingerprint=None):
    book = body.book
    if body.id != book_id or book.id != book_id or book.at >= len(book.pages):
        raise HTTPException(422, "作业或页码不匹配")
    if len({p.id for p in book.pages}) != len(book.pages):
        raise HTTPException(422, "重复的页面")
    if any(len(p.strokes) != len({s.id for s in p.strokes}) for p in book.pages):
        raise HTTPException(422, "重复的笔画编号")
    if any(len(xy) < 2 for p in book.pages for stroke in p.strokes for xy in stroke.points):
        raise HTTPException(422, "笔迹坐标不完整")
    data = book.model_dump(mode="json", exclude_none=True)
    raw = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    if len(raw) > 8 * 1024 * 1024:
        raise HTTPException(413, "作业超过同步上限，已保留在本机")
    digest = fingerprint or hashlib.sha256(str(body.revision).encode() + b":" + raw).hexdigest()
    owner = user.id
    op = str(body.operation_id)
    receipts = sa.select(writes.c.fingerprint, writes.c.revision).where(
        writes.c.owner == owner, writes.c.book == book_id, writes.c.operation_id == op)

    def replay():
        prior = db.execute(receipts).first()
        if prior and prior.fingerprint != digest:
            raise conflict()
        return {"revision": prior.revision} if prior else None

    if prior := replay():
        return prior
    revision = body.revision + 1
    values = dict(name=book.name, updated=datetime.now(timezone.utc), revision=revision, content=data)
    try:
        if body.revision == 0:
            db.execute(books.insert().values(owner=owner, id=book_id, **values))
        else:
            saved = db.execute(books.update().where(books.c.id == book_id, books.c.owner == owner,
                               books.c.revision == body.revision).values(**values))
            if saved.rowcount != 1:
                if prior := replay():
                    return prior
                raise conflict()
        db.execute(writes.insert().values(owner=owner, book=book_id, operation_id=op,
                                          fingerprint=digest, revision=revision))
        db.commit()
    except IntegrityError:
        db.rollback()
        if prior := replay():
            return prior
        raise conflict() from None
    return {"revision": revision}


class PageEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Identifier
    fields: dict = Field(default_factory=dict)
    events: dict[Identifier, dict] = Field(default_factory=dict)
    remove: list[Identifier] = Field(default_factory=list)
    put: list[Stroke] = Field(default_factory=list)
    order: list[Identifier] | None = None


class Increment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Identifier
    revision: int = Field(ge=1, strict=True)
    operation_id: UUID
    fields: dict = Field(default_factory=dict)
    order: list[Identifier] | None = None
    edits: list[PageEdit]


def apply_changes(data: dict, change: Increment) -> Notebook:
    """The revision is checked before applying any operations. Revalidate the result as a full book."""
    if set(change.fields) & {"id", "pages"}:
        raise HTTPException(422, "作业标识或页面更新无效")
    pages = {p["id"]: p for p in data["pages"]}
    for edit in change.edits:
        if set(edit.fields) & {"id", "strokes"}:
            raise HTTPException(422, "页面标识或笔迹更新无效")
        page = pages.get(edit.id, {"id": edit.id, "strokes": []})
        strokes = {s["id"]: s for s in page["strokes"]}
        for sid in edit.remove:
            if sid not in strokes:
                raise conflict()
            del strokes[sid]
        strokes.update({s.id: s.model_dump(mode="json") for s in edit.put})
        keys = list(strokes) if edit.order is None else edit.order
        if len(keys) != len(strokes) or set(keys) != set(strokes):
            raise HTTPException(422, "笔画顺序不完整")
        pages[edit.id] = {**page, **edit.fields, "strokes": [strokes[k] for k in keys]}
        if edit.events:
            pages[edit.id]["events"] = {**page.get("events", {}), **edit.events}
    order = list(pages) if change.order is None else change.order
    if not all(k in pages for k in order):
        raise HTTPException(422, "作业页不存在")
    try:
        return Notebook.model_validate({**data, **change.fields, "pages": [pages[k] for k in order]})
    except ValidationError:
        raise HTTPException(422, "作业更新不完整") from None


@router.patch("/{book_id}")
def patch_book(book_id: Identifier, body: Increment, user: Principal, db: Db):
    if book_id != body.id:
        raise HTTPException(422, "作业不匹配")
    digest = hashlib.sha256(body.model_dump_json().encode()).hexdigest()
    row = db.execute(sa.select(books.c.content, books.c.revision).where(
        books.c.id == book_id, books.c.owner == user.id).with_for_update()).first()
    if not row:
        raise HTTPException(404, "找不到这本作业")
    if row.revision != body.revision:
        receipt = db.execute(sa.select(writes.c.fingerprint, writes.c.revision).where(
            writes.c.owner == user.id, writes.c.book == book_id,
            writes.c.operation_id == str(body.operation_id))).first()
        if receipt and receipt.fingerprint == digest:
            return {"revision": receipt.revision}
        raise conflict()
    book = apply_changes(row.content, body)
    return persist(book_id, Save(id=book_id, book=book, revision=body.revision,
                                 operation_id=body.operation_id), user, db, digest)
