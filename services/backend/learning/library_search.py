"""Look up text in owned course files and notes and link back to the matching page."""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
from threading import Lock

import httpx
from fastapi import APIRouter, Query
from sqlalchemy import func, select

from .auth import Db, Principal
from .db import Asset, Binding
from .library_index import PAGED, PENDING, REVISION, SEARCHABLE, SPACE, extract, normalize, ready
from .library_schema import documents, pages
from .workspace import clean_preview, document_url
from .workspace_schema import notes

router = APIRouter(prefix="/api/workspace/library-search")
_NOTE_CACHE: OrderedDict[tuple[str, str, int], tuple[str, str]] = OrderedDict()
_NOTE_CACHE_LOCK = Lock()
_NOTE_CACHE_MAX = 512


def find_match(value, phrase, *, clean=False):
    raw = clean_preview(value, limit=len(value)) if clean else value
    normalized = SPACE.sub(" ", raw).strip()
    offset = normalized.casefold().find(phrase)
    if offset < 0:
        # Extracted Chinese PDF text sometimes inserts a space between glyphs.
        normalized = re.sub(r"(?<=[\u3400-\u9fff]) (?=[\u3400-\u9fff])", "", normalized)
        offset = normalized.casefold().find(phrase)
    if offset < 0:
        return None
    start = max(0, offset - 40)
    end = min(len(normalized), offset + len(phrase) + 80)
    return ("…" if start else "") + normalized[start:end] + ("…" if end < len(normalized) else "")


def _cached_note(owner: str, doc_url: str, revision: int | None):
    if revision is None:
        return None
    with _NOTE_CACHE_LOCK:
        hit = _NOTE_CACHE.get((owner, doc_url, revision))
        if hit is not None:
            _NOTE_CACHE.move_to_end((owner, doc_url, revision))
        return hit


def _store_note(owner: str, doc_url: str, revision: int | None, title: str, plain: str):
    if revision is None:
        return
    with _NOTE_CACHE_LOCK:
        _NOTE_CACHE[(owner, doc_url, revision)] = (title, plain)
        _NOTE_CACHE.move_to_end((owner, doc_url, revision))
        while len(_NOTE_CACHE) > _NOTE_CACHE_MAX:
            _NOTE_CACHE.popitem(last=False)


def _file_hits(db, owner, courses, needle):
    owned = [Asset.owner == owner, Asset.internal_snapshot.is_(False)]
    if courses:
        owned.append(Asset.course_id.in_(courses))
    counts = db.execute(select(documents.c.state, documents.c.revision, func.count()).select_from(Asset)
        .outerjoin(documents, documents.c.asset_id == Asset.id)
        .where(*owned, Asset.name.op("~*")(r"\.(md|txt|pdf|docx|pptx?)$"))
        .group_by(documents.c.state, documents.c.revision)).all()
    pending = sum(count for state, rev, count in counts if rev != REVISION or state in PENDING)
    incomplete = sum(count for state, rev, count in counts if rev == REVISION
                     and state in ("failed", "empty", "partial", "unbound"))
    # Only transfer matching pages to the application. Spread the first hits
    # across files so that a large book cannot crowd out an entire course.
    hits = (select(Asset.id, Asset.name, Asset.course_id, pages.c.page,
                   func.row_number().over(partition_by=Asset.id, order_by=pages.c.page).label("rank"))
            .select_from(Asset).join(documents, documents.c.asset_id == Asset.id)
            .join(pages, pages.c.asset_id == Asset.id)
            .where(*owned, ready(), func.strpos(pages.c.folded, needle) > 0)
            .subquery())
    query = select(hits, pages.c.body, pages.c.ocr).join(pages, (pages.c.asset_id == hits.c.id) & (pages.c.page == hits.c.page)
        ).where(hits.c.rank <= 3).order_by(hits.c.rank, hits.c.name, hits.c.id).limit(24)
    matches = []
    for row in db.execute(query):
        snippet = find_match(row.body, needle)
        if snippet:
            number = row.page if Path(row.name).suffix.lower() in PAGED else None
            matches.append(dict(title=row.name, snippet=snippet, source=dict(
                asset_id=row.id, name=row.name, course_id=row.course_id, page=number,
                **({"ocr": True} if row.ocr else {}))))
    return matches, pending, incomplete


def workspace_hits(db, owner, needle, courses=()):
    """Use named columns only; never read notebook strokes or expose another user's sources."""
    from .classroom_schema import recordings as rec, courses as course
    from .advice_schema import schedule as lesson
    from .workbook_sync import books
    q = (select(rec.c.id, rec.c.segments, course.c.name, lesson.c.course_id, lesson.c.starts)
         .select_from(rec.outerjoin(lesson, (rec.c.lesson_id == lesson.c.id) & (lesson.c.owner == owner))
                      .outerjoin(course, (lesson.c.course_id == course.c.id) & (course.c.owner == owner)))
         .where(rec.c.owner == owner, rec.c.segments.is_not(None))
         .order_by(lesson.c.starts.desc().nulls_last(), rec.c.id))
    if courses:
        q = q.where(lesson.c.course_id.in_(courses))
    audio = []
    for row in db.execute(q.execution_options(yield_per=8)):
        for pos, seg in enumerate(row.segments or ()):
            if not isinstance(seg, dict):
                continue
            hit = find_match(str(seg.get("text") or ""), needle)
            if not hit:
                continue
            ms = max(0, int(seg.get("start_ms") or 0))
            audio.append(dict(title=f"{row.name or '课堂原声'} · {ms//60000:02d}:{ms//1000%60:02d}",
                              snippet=hit, source=dict(recording_id=row.id, course_id=row.course_id,
                                                      segment=pos, start_ms=ms)))
            if len(audio) >= 40:
                break
        if len(audio) >= 40:
            break
    drafts = []
    b = books.c
    book_course = b.content["course_id"].as_string()
    query = select(b.id, b.name, book_course.label("course")).where(b.owner == owner).order_by(b.updated.desc())
    if courses:
        query = query.where(book_course.in_(courses))
    for row in db.execute(query):
        if find_match(row.name, needle):
            drafts.append(dict(title=row.name, snippet="继续书写", source=dict(book_id=row.id, course_id=row.course)))
            if len(drafts) >= 40:
                break
    return audio + drafts


@router.get("")
def search(user: Principal, db: Db, q: str = Query(min_length=2, max_length=160),
           course_id: str | None = None, detail: bool = False, expand: bool = False):
    needle = normalize(q).casefold()
    if len(needle) < 2:
        return {"matches": [], "pending": 0, "incomplete": 0} if detail else []
    courses = course_id.split(",")[:80] if course_id else []
    matches, pending, incomplete = _file_hits(db, user.id, courses, needle)
    bound = db.get(Binding, user.id)
    note_rows = select(notes).where(notes.c.owner == user.id, notes.c.origin == (bound.deeptutor if bound else ""))
    if courses:
        note_rows = note_rows.where(notes.c.source["course_id"].as_string().in_(courses))
    rows = db.execute(note_rows).mappings().all()
    if rows and bound:
        revisions: dict[str, int] = {}
        with httpx.Client(trust_env=False, timeout=8) as shared_client:
            try:
                docs = shared_client.get(bound.deeptutor + "/api/documents").raise_for_status().json().get("documents") or []
                revisions = {d["id"]: int(d["revision"]) for d in docs if "id" in d and d.get("revision") is not None}
            except httpx.RequestError:
                # A tutor outage must not trigger a timeout for every note or
                # keep the already available file matches from the student.
                incomplete += len(rows)
                rows = []
            except httpx.HTTPStatusError as error:
                if error.response.status_code != 404:
                    incomplete += len(rows)
                    rows = []
            except (KeyError, ValueError, TypeError, AttributeError):
                revisions = {}

            def note_result(row):
                url = document_url(row)
                rev = revisions.get(row.document)
                cached = _cached_note(user.id, url, rev)
                if cached is not None:
                    title, plain = cached
                else:
                    try:
                        document = shared_client.get(url).raise_for_status().json()
                        title = document.get("title") or ""
                        plain = clean_preview(document.get("content") or "", limit=200_000)
                        _store_note(user.id, url, document.get("revision", rev), title, plain)
                    except (httpx.HTTPError, KeyError, ValueError):
                        return False
                if snippet := find_match(plain, needle):
                    return dict(title=title, snippet=snippet, source={**row.source, "note_id": row.id})
                return None

            with ThreadPoolExecutor(max_workers=8) as pool:
                for match in pool.map(note_result, rows):
                    if match is False:
                        incomplete += 1
                    elif match:
                        matches.append(match)
    if expand and detail:
        matches = matches[:40] + workspace_hits(db, user.id, needle, courses)
        return {"matches": matches, "pending": pending, "incomplete": incomplete}
    if detail:
        return {"matches": matches[:40], "pending": pending, "incomplete": incomplete}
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
        wanted = requested_page(query) if suffix in PAGED and len(asset_ids) == 1 else None
        stmt = select(pages.c.page, pages.c.body).join(documents, pages.c.asset_id == documents.c.asset_id
              ).join(Asset, Asset.id == documents.c.asset_id).where(
                Asset.id == asset.id, Asset.owner == owner, Asset.internal_snapshot.is_(False), ready())
        if wanted:
            stmt = stmt.where(pages.c.page == wanted)
        entries = db.execute(stmt.order_by(pages.c.page)).all()
        # The chat request may immediately follow the upload, before the
        # worker starts. Never run Office conversion from the search endpoint.
        if not entries and not wanted and suffix != ".ppt" and asset.size <= 4 * 1024 * 1024:
            path = Path(os.environ["FILE_ROOT"]) / asset.id
            try:
                entries = list(enumerate(extract(path, suffix), 1))
            except Exception:
                continue
        weighted = []
        # Only a bounded set of terms is relevant to an interactive question.
        keywords = sorted(terms, key=lambda t: (-len(t), t))[:48]
        for number, content in entries:
            if not content:
                continue
            plain = normalize(content)
            lower = plain.casefold()
            hits = [term for term in keywords if term in lower]
            points = sum(min(5, len(term)) for term in hits)
            if points or len(asset_ids) == 1:
                offset = max(0, lower.find(hits[0]) - 500) if hits else 0
                weighted.append((points, number, plain[offset:offset + 2400]))
        for score, number, content in sorted(weighted, key=lambda p: (-p[0], p[1]))[:3]:
            matches.append((score, {"title": asset.name, "page": number, "content": content}))
    return [item for _, item in sorted(matches, key=lambda hit: -hit[0])[:6]]


def requested_page(query):
    found = re.findall(r"(?:第\s*([1-9]\d{0,4})\s*[页張张]|(?<!\w)(?:page|p\.)\s*([1-9]\d{0,4})(?!\d))", query, re.I)
    nums = {int(zh or en) for zh, en in found}
    return nums.pop() if len(nums) == 1 else None
