"""Page text prepared by the existing agent worker, outside search requests."""
import asyncio
from io import BytesIO
import logging
import os
from pathlib import Path
import re
import time
from uuid import uuid4
from xml.etree import ElementTree
from zipfile import ZipFile

import httpx
from fastapi import HTTPException
from pypdf import PdfReader
from sqlalchemy import and_, bindparam, delete, or_, select, update
from sqlalchemy.dialects.postgresql import insert

from .db import Asset, Binding, sessions
from .library_schema import documents, pages

REVISION = 1
TEXT = {".txt", ".md"}
PAGED = {".pdf", ".ppt", ".pptx"}
SEARCHABLE = TEXT | PAGED | {".docx"}
VISIBLE = ("ready", "partial")
PENDING = ("queued", "indexing", "rendering")
MAX_CHARS = 8_000_000
MAX_PAGE = 240_000
SURROGATE = re.compile(r"[\ud800-\udfff]")
SPACE = re.compile(r"\s+")
CJK_GAP = re.compile(r"(?<=[\u3400-\u9fff]) (?=[\u3400-\u9fff])")
log = logging.getLogger(__name__)


def normalize(text):
    return CJK_GAP.sub("", SPACE.sub(" ", text.replace("\x00", " ")).strip())


def _office_xml(archive, name):
    # Ignore pictures and embedded objects. Bound the expanded XML, too.
    if archive.getinfo(name).file_size > 8 * 1024 * 1024:
        raise ValueError("office part too large")
    return ElementTree.fromstring(archive.read(name))


def _slide_order(archive):
    # Copying or dragging slides in PowerPoint changes presentation order
    # without renumbering slide1.xml, slide2.xml, ...
    try:
        rels = _office_xml(archive, "ppt/_rels/presentation.xml.rels")
        paths = {rel.get("Id"): rel.get("Target", "") for rel in rels
                 if rel.get("Type", "").endswith("/slide") and rel.get("TargetMode") != "External"}
        doc = _office_xml(archive, "ppt/presentation.xml")
        ordered = []
        for slide in doc.findall("./{*}sldIdLst/{*}sldId"):
            ref = next((v for k, v in slide.attrib.items() if k.endswith("}id")), None)
            part = paths.get(ref, "")
            name = part.lstrip("/") if part.startswith("/") else "ppt/" + part
            ordered.append(name if re.fullmatch(r"ppt/slides/slide[0-9]+\.xml", name) else None)
        if ordered:
            return ordered
    except (KeyError, ElementTree.ParseError, ValueError):
        pass
    return sorted((x for x in archive.namelist() if re.fullmatch(r"ppt/slides/slide[0-9]+\.xml", x)),
                  key=lambda x: int(x.removeprefix("ppt/slides/slide").removesuffix(".xml")))


def extract(path, suffix, preview=None, scans=None):
    """Yield even unreadable pages to preserve their original page numbers."""
    if suffix in TEXT:
        raw = path.read_bytes()
        try:
            yield raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            yield raw.decode("gb18030", errors="replace")
    elif suffix in {".docx", ".pptx"}:
        with ZipFile(path) as archive:
            entries = ["word/document.xml"] if suffix == ".docx" else _slide_order(archive)
            for number, name in enumerate(entries, 1):
                try:
                    root = _office_xml(archive, name)
                    text = "\n".join("".join(c.text or "" for c in p.iter() if c.tag.endswith("}t"))
                                     for p in root.iter() if p.tag.endswith("}p"))
                    if (scans is not None and suffix == ".pptx" and number <= 6000 and len(text.strip()) < 150
                            and any(node.tag.endswith("}pic") for node in root.iter())):
                        scans.append(number)
                    yield text
                except (ElementTree.ParseError, KeyError, ValueError):
                    yield None
    else:
        with (BytesIO(preview) if suffix == ".ppt" else path.open("rb")) as stream:
            pdf = PdfReader(stream)
            if pdf.is_encrypted:
                return
            for number, page in enumerate(pdf.pages, 1):
                try:
                    text = page.extract_text() or ""
                except Exception:
                    text = None
                if scans is not None and number <= 6000:
                    # Converted slides may share thousands of resource entries. Do not
                    # traverse every embedded image to decide whether to render one page.
                    if suffix == ".ppt":
                        if len((text or "").strip()) < 150 and page.get("/Resources") and page["/Resources"].get("/XObject"):
                            scans.append(number)
                    elif not (text or "").strip():
                        try:
                            if page.images:
                                scans.append(number)
                        except Exception:
                            text = None
                yield text


def page_pairs(folded):
    """Candidate filter only. Confirm every hit against the actual text."""
    pairs = set()
    for n in range(1, len(folded)):
        if folded[n].isalnum() and folded[n-1].isalnum():
            pairs.add(folded[n-1:n+1])
            if len(pairs) > 3000:
                # Keep very long, vocabulary-dense pages searchable by direct
                # verification, without an unbounded array or a truncated index.
                return ["*"]
    return sorted(pairs)


def fill_pairs(batch=64):
    """Repair old page indexes without reopening files or blocking readers."""
    with sessions.begin() as db:
        p = pages.c
        rows = db.execute(select(p.asset_id, p.page, p.folded).where(p.pairs.is_(None))
                          .order_by(p.asset_id, p.page).limit(batch).with_for_update(skip_locked=True)).all()
        if not rows:
            return 0
        db.execute(update(pages).where(p.asset_id == bindparam("key"), p.page == bindparam("num"))
                   .values(pairs=bindparam("tokens")), [
            {"key": row.asset_id, "num": row.page, "tokens": page_pairs(row.folded)} for row in rows])
        return len(rows)


def enqueue(db, asset):
    if asset.internal_snapshot or Path(asset.name).suffix.lower() not in SEARCHABLE:
        return
    db.execute(insert(documents).values(asset_id=asset.id, revision=REVISION,
               attempts=0, state="queued", after=0).on_conflict_do_nothing())


def _seed(db):
    # After migration, catch up on old files in small batches. Never enqueue
    # internal snapshots or silently turn them into searchable documents.
    rows = db.scalars(select(Asset).outerjoin(documents, documents.c.asset_id == Asset.id).where(
        Asset.internal_snapshot.is_(False), Asset.name.op("~*")(r"\.(md|txt|pdf|docx|pptx?)$"),
        or_(documents.c.asset_id.is_(None), documents.c.revision < REVISION),
    ).order_by(Asset.size, Asset.id).limit(24)).all()
    if rows:
        db.execute(insert(documents).values([dict(asset_id=row.id, revision=REVISION, attempts=0,
            state="queued", after=0) for row in rows]).on_conflict_do_update(
                index_elements=[documents.c.asset_id], where=documents.c.revision < REVISION,
                set_=dict(revision=REVISION, attempts=0, state="queued", after=0, lease=None, preview=None)))


def claim(*, render=False):
    now = int(time.time())
    with sessions.begin() as db:
        eligible = documents.c.state == "rendering" if render else or_(
            documents.c.state.in_(("queued", "indexing")),
            and_(documents.c.state == "unbound", select(Binding.owner).where(Binding.owner == Asset.owner).exists()))
        pending = select(Asset, documents.c.attempts).join(
            documents, documents.c.asset_id == Asset.id).where(
                Asset.internal_snapshot.is_(False), documents.c.revision == REVISION,
                eligible, documents.c.after <= now
            ).order_by(documents.c.after, Asset.size, Asset.id).limit(1).with_for_update(
                of=documents, skip_locked=True)
        row = db.execute(pending).first()
        if not row and not render:
            _seed(db)
            row = db.execute(pending).first()
        if not row:
            return None
        asset, attempts = row
        lease = str(uuid4())
        db.execute(update(documents).where(documents.c.asset_id == asset.id).values(
            state="rendering" if render else "indexing", lease=lease,
            after=now + (750 if render else 300), attempts=attempts + 1))
        origin = db.scalar(select(Binding.deeptutor).where(Binding.owner == asset.owner))
        return asset, lease, origin, attempts + 1


def binary_slides(asset):
    suffix = Path(asset.name).suffix.lower()
    if suffix == ".pptx":
        # Renaming a legacy presentation to .pptx does not create a ZIP.
        # Route the original through the same owner-bound preview converter.
        try:
            with (Path(os.environ["FILE_ROOT"]) / asset.id).open("rb") as stream:
                return stream.read(8) == bytes.fromhex("d0cf11e0a1b11ae1")
        except OSError:
            return False  # Normal collection will record the read error.
    return suffix == ".ppt"


def _collect(asset, origin, scans=None, *, render=False):
    path = Path(os.environ["FILE_ROOT"]) / asset.id
    suffix = Path(asset.name).suffix.lower()
    preview = None
    if binary_slides(asset):
        suffix = ".ppt"
        from .workspace import background_slide, convert_slide
        if not origin:
            raise ValueError("no slide service")
        preview = (background_slide if render else convert_slide)(origin, asset)
    records = []
    remaining = MAX_CHARS
    partial = False
    scan_slides = suffix in (".ppt", ".pptx") and os.getenv("ALAN_SLIDE_OCR") == "1"
    stream = extract(path, suffix, preview, scans if suffix == ".pdf" or scan_slides else None)
    for number, content in enumerate(stream, 1):
        if number > 6000 or remaining <= 0:
            partial = True
            break
        if content is None:
            partial = True
            continue
        # Some PDF font maps expose UTF-16 code units. Psycopg cannot bind
        # unpaired surrogates. Repair pairs before clipping by character index.
        if SURROGATE.search(content):
            data = content.encode("utf-16-le", errors="surrogatepass")
            try:
                content = data.decode("utf-16-le")
            except UnicodeDecodeError:
                content = data.decode("utf-16-le", errors="replace")
                partial = True
        body = SPACE.sub(" ", content.replace("\x00", " ")).strip()
        if not body:
            continue
        limit = remaining if suffix in TEXT | {".docx"} else min(MAX_PAGE, remaining)
        partial |= len(body) > limit
        body = body[:limit]
        remaining -= len(body)
        folded = CJK_GAP.sub("", body).casefold()
        records.append({"asset_id": asset.id, "page": number, "body": body,
                        "folded": folded, "pairs": page_pairs(folded)})
    state = "empty" if not records else "partial" if partial else "ready"
    if scan_slides and scans and not preview and origin:
        from .workspace import convert_slide
        try:
            preview = convert_slide(origin, asset)
        except (OSError, httpx.HTTPError, HTTPException):
            log.warning("Optional slide OCR preview unavailable")
    if preview and len(preview) > 48 * 1024 * 1024:
        preview = None
    if scan_slides and scans and not preview:
        scans.clear()
    return records, state, preview


def process(asset, lease, origin, attempt, *, render=False):
    # Extraction and calls to the student's own slide service hold no DB lock.
    if (not origin or not render) and binary_slides(asset):
        # Keep a multi-minute legacy conversion off the queue for normal
        # uploads, OCR and pending questions. Wait for a binding if needed.
        with sessions.begin() as db:
            db.execute(update(documents).where(documents.c.asset_id == asset.id,
                documents.c.lease == lease, documents.c.revision == REVISION).values(
                state="rendering" if origin else "unbound", attempts=0, after=0, lease=None))
        return
    scans = []
    delay = 0
    try:
        records, state, preview = _collect(asset, origin, scans, render=render)
    except Exception as error:
        log.warning("library extraction failed type=%s attempt=%s", type(error).__name__, attempt)
        code = error.response.status_code if isinstance(error, httpx.HTTPStatusError) else None
        final = attempt >= 3 or (render and (code in (413, 415, 422, 504) or isinstance(error, httpx.ReadTimeout)))
        if code == 429 and render:
            # A busy slot is not a failed conversion. Another worker may
            # still be finishing after a restart.
            attempt, final = attempt - 1, False
        state = "failed" if final else "rendering" if render else "queued"
        delay = 0 if final else 30 * max(attempt, 1)
        records, preview = [], None
    with sessions.begin() as db:
        accepted = db.execute(update(documents).where(
            documents.c.asset_id == asset.id, documents.c.lease == lease,
            documents.c.revision == REVISION,
        ).values(state=state, lease=None, after=int(time.time()) + delay if delay else 0, attempts=attempt,
                 preview=preview)).rowcount
        if not accepted:
            return  # removed, or a newer worker already took the lease
        from .library_scan import enqueue as enqueue_scans
        enqueue_scans(db, asset.id, scans if state in ("ready", "partial", "empty") else [])
        db.execute(delete(pages).where(pages.c.asset_id == asset.id))
        for start in range(0, len(records), 50):
            db.execute(pages.insert(), records[start:start + 50])


def ready():
    return and_(documents.c.revision == REVISION, documents.c.state.in_(VISIBLE))


def cached_preview(db, asset):
    return db.scalar(select(documents.c.preview).join(Asset, Asset.id == documents.c.asset_id).where(
        Asset.owner == asset.owner, Asset.id == asset.id, Asset.internal_snapshot.is_(False),
        documents.c.revision == REVISION))


async def worker():
    await asyncio.gather(_imports(), _presentations())


async def _presentations():
    while True:
        try:
            if work := await asyncio.to_thread(claim, render=True):
                await asyncio.to_thread(process, *work, render=True)
                continue
        except Exception as error:
            log.warning("legacy import pending type=%s", type(error).__name__)
        await asyncio.sleep(3)


async def _imports():
    from .library_scan import run_one as scan_page
    from .study_wait import refresh
    while True:
        try:
            await asyncio.to_thread(refresh)
        except Exception as error:
            log.warning("pending page request type=%s", type(error).__name__)
        try:
            work = await asyncio.to_thread(claim)
            if work:
                await asyncio.to_thread(process, *work)
                continue
            if await asyncio.to_thread(fill_pairs) or await asyncio.to_thread(scan_page):
                await asyncio.sleep(0.02)
                continue
        except Exception as error:
            log.warning("library indexing pending type=%s", type(error).__name__)
        await asyncio.sleep(3)
