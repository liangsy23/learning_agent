"""Revisioned editable notebooks. IDs are scoped to the authenticated owner."""
from datetime import datetime, timezone
import hashlib
import json
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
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
    rows = db.execute(sa.select(books.c.id, books.c.revision, books.c.name, books.c.updated)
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
    book = body.book
    if body.id != book_id or book.id != book_id or book.at >= len(book.pages):
        raise HTTPException(422, "作业或页码不匹配")
    if len({p.id for p in book.pages}) != len(book.pages):
        raise HTTPException(422, "重复的页面")
    if any(len(xy) < 2 for p in book.pages for stroke in p.strokes for xy in stroke.points):
        raise HTTPException(422, "笔迹坐标不完整")
    data = book.model_dump(mode="json", exclude_none=True)
    raw = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    if len(raw) > 8 * 1024 * 1024:
        raise HTTPException(413, "作业超过同步上限，已保留在本机")
    digest = hashlib.sha256(str(body.revision).encode() + b":" + raw).hexdigest()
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
