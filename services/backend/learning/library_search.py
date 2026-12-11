"""Look up text in owned course files and notes and link back to the matching page."""
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import os
from pathlib import Path
import re
from xml.etree import ElementTree
from zipfile import ZipFile

import httpx
from fastapi import APIRouter, Query
from pypdf import PdfReader
from sqlalchemy import select

from .auth import Db, Principal
from .db import Asset, Binding
from .workspace import document_url
from .workspace_schema import notes

router = APIRouter(prefix="/api/workspace/library-search")
TEXT = {".txt", ".md"}
SEARCHABLE = TEXT | {".pdf", ".docx", ".pptx"}


@lru_cache(maxsize=64)
def file_text(path, signature, suffix):
    if suffix in TEXT:
        return (Path(path).read_text(encoding="utf-8-sig", errors="replace"),)
    if suffix in {".docx", ".pptx"}:
        with ZipFile(path) as archive:
            if suffix == ".docx":
                entries = ["word/document.xml"]
            else:
                entries = sorted(
                    (name for name in archive.namelist() if re.fullmatch(r"ppt/slides/slide[0-9]+\.xml", name)),
                    key=lambda name: int(name.removeprefix("ppt/slides/slide").removesuffix(".xml")),
                )
            pages = []
            for name in entries:
                info = archive.getinfo(name)
                try:
                    if info.file_size > 8 * 1024 * 1024:
                        pages.append("")
                        continue
                    with archive.open(info) as source:
                        # A slide or document body can contain huge embedded
                        # objects. Only the native paragraph text is read here.
                        root = ElementTree.fromstring(source.read(8 * 1024 * 1024 + 1))
                    paragraphs = [
                        "".join(child.text or "" for child in node.iter() if child.tag.endswith("}t"))
                        for node in root.iter() if node.tag.endswith("}p")
                    ]
                    pages.append("\n".join(paragraphs))
                except (ElementTree.ParseError, ValueError):
                    pages.append("")
            return tuple(pages)
    with Path(path).open("rb") as stream:
        pdf = PdfReader(stream)
        if pdf.is_encrypted:
            return ()
        pages = []
        for page in pdf.pages:
            try:
                pages.append(page.extract_text() or "")
            except Exception:
                pages.append("")
        return tuple(pages)


SPACE = re.compile(r"\s+")


def find_match(value, phrase):
    normalized = SPACE.sub(" ", value).strip()
    offset = normalized.casefold().find(phrase)
    if offset < 0:
        # Extracted Chinese PDF text sometimes inserts a space between glyphs.
        normalized = re.sub(r"(?<=[\u3400-\u9fff]) (?=[\u3400-\u9fff])", "", normalized)
        offset = normalized.casefold().find(phrase)
    if offset < 0:
        return None
    start = max(0, offset - 40)
    end = min(len(normalized), offset + len(phrase) + 70)
    return ("…" if start else "") + normalized[start:end] + ("…" if end < len(normalized) else "")


@router.get("")
def search(user: Principal, db: Db, q: str = Query(min_length=2, max_length=160),
           course_id: str | None = None):
    needle = SPACE.sub(" ", q).strip().casefold()
    if len(needle) < 2:
        return []
    assets = select(Asset).where(Asset.owner == user.id, Asset.internal_snapshot.is_(False))
    bound = db.get(Binding, user.id)
    note_rows = select(notes).where(notes.c.owner == user.id, notes.c.origin == (bound.deeptutor if bound else ""))
    if course_id:
        assets = assets.where(Asset.course_id == course_id)
        note_rows = note_rows.where(notes.c.source["course_id"].as_string() == course_id)
    matches = []
    for asset in db.scalars(assets.order_by(Asset.name)):
        suffix = Path(asset.name).suffix.lower()
        candidate = Path(os.environ["FILE_ROOT"]) / asset.id
        try:
            if suffix not in SEARCHABLE:
                continue
            stat = candidate.stat()
            pages = file_text(str(candidate), (stat.st_mtime_ns, stat.st_size), suffix)
        except Exception:
            continue
        for index, page in enumerate(pages, 1):
            if snippet := find_match(page, needle):
                matches.append(dict(title=asset.name, snippet=snippet, source=dict(
                    asset_id=asset.id, name=asset.name, course_id=asset.course_id, page=index if suffix in {".pdf",".pptx"} else None)))
                break
        if len(matches) >= 24:
            break

    def note_result(row):
        try:
            with httpx.Client(trust_env=False, timeout=6) as client:
                document = client.get(document_url(row)).raise_for_status().json()
            if snippet := find_match(document.get("content") or "", needle):
                return dict(title=document["title"], snippet=snippet, source={**row.source, "note_id":row.id})
        except (httpx.HTTPError, KeyError, ValueError):
            return None
        return None

    with ThreadPoolExecutor(max_workers=4) as pool:
        for match in pool.map(note_result, db.execute(note_rows).mappings().all()):
            if match:
                matches.append(match)
    return matches[:40]


def local_excerpts(db, owner, asset_ids, query):
    """Offer bounded verbatim excerpts while automatic embeddings are building."""
    terms = set(re.findall(r"[a-zA-Z0-9]{3,}|[\u3400-\u9fff]{2,}", query.casefold()))
    terms |= {term[i:i+2] for term in list(terms) if re.fullmatch(r"[\u3400-\u9fff]+", term)
              for i in range(len(term) - 1)}
    assets = db.scalars(select(Asset).where(Asset.owner == owner, Asset.id.in_(asset_ids),
                                           Asset.internal_snapshot.is_(False)).limit(4))
    matches = []
    for asset in assets:
        suffix = Path(asset.name).suffix.lower()
        if suffix not in SEARCHABLE:
            continue
        candidate = Path(os.environ["FILE_ROOT"]) / asset.id
        try:
            stat = candidate.stat()
            pages = file_text(str(candidate), (stat.st_mtime_ns, stat.st_size), suffix)
        except Exception:
            continue
        weighted = []
        for number, content in enumerate(pages, 1):
            if not content.strip():
                continue
            plain = SPACE.sub(" ", content).casefold()
            points = sum(min(5, len(term)) for term in terms if term in plain)
            if points or len(asset_ids) == 1:
                weighted.append((points, number, content))
        for _, number, content in sorted(weighted, key=lambda p: (-p[0], p[1]))[:3]:
            matches.append({"title": asset.name, "page": number, "content": content[:2400]})
    return matches[:6]
