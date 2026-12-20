"""Turn-scoped material. Search rankings must never replace a student's explicit files."""
from itertools import islice
import os
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile

from pypdf import PdfReader
from pypdf.errors import PyPdfError
from sqlalchemy import select

from .library_index import MAX_CHARS, PAGED, TEXT, binary_slides, extract, ready
from .library_schema import documents, pages

PLAIN = TEXT | {".csv", ".log", ".json", ".py", ".m", ".c", ".cpp", ".java", ".js", ".ts"}


# Same initial character allowance as a complete report. This is a transport
# budget, not a claim about the tokenizer or how many pages a model understands.
def material_budget():
    return max(1, int(os.getenv("ALAN_MATERIAL_CHARS", "96000")))


def shares(sizes, budget):
    """Redistribute unused shares of small files before clipping large ones."""
    result = [0] * len(sizes)
    for rank, i in enumerate(sorted(range(len(sizes)), key=sizes.__getitem__)):
        result[i] = min(sizes[i], budget // (len(sizes) - rank))
        budget -= result[i]
    return result


def bounded(text, limit):
    if len(text) <= limit:
        return text
    gap = "\n〔中间内容未传入〕\n"
    if limit <= len(gap) + 1:
        return text[:limit]
    half = (limit - len(gap)) // 2
    return text[:half] + gap + text[-(limit - len(gap) - half):]


def plain_text(path, offset=0, length=MAX_CHARS):
    def read(encoding):
        with path.open(encoding=encoding, errors="replace" if encoding == "gb18030" else "strict") as file:
            remaining = offset
            while remaining:
                chunk = file.read(min(remaining, 65536))
                if not chunk:
                    return ""
                remaining -= len(chunk)
            return file.read(length)
    try:
        return read("utf-8-sig")
    except UnicodeDecodeError:
        return read("gb18030")


_NUM = r"[1-9]\d{0,4}"
_LIST = _NUM + r"(?:\s*(?:、|,|，|和|及|与|到|至|[-–—~]|and|to)\s*(?:第\s*)?" + _NUM + r")*"
_PAGE = re.compile(r"(?<!\d)(?:第\s*)?(" + _LIST + r")\s*[页張张]|(?<![a-z])(?:pages?\s+|pp?\.\s*)(" + _LIST + r")(?!\d)", re.I)


def requested_pages(query, total):
    """Expand lists and ranges within the actual document only."""
    def digit(match):
        digits = "零一二三四五六七八九"
        token = match[0].replace("两", "二")
        if "十" in token:
            tens, ones = token.split("十")
            return str((digits.index(tens) if tens else 1) * 10 + (digits.index(ones) if ones else 0))
        return str(digits.index(token))

    query = re.sub(r"(?<=第)(?:[一二两三四五六七八九]?十[一二三四五六七八九]?|[一二两三四五六七八九])(?=[页张])", digit, query)
    numbers = {total} if total and re.search(r"最后一页|末页|尾页|last page", query, re.I) else set()
    for match in _PAGE.finditer(query):
        group = match[1] or match[2]
        previous = None
        for item in re.finditer(_NUM, group):
            n = int(item[0])
            if previous and re.search(r"到|至|[-–—~]|to", group[previous.end():item.start()], re.I):
                start, end = sorted((int(previous[0]), n))
                numbers.update(range(start, min(end, total) + 1))
            if n <= total:
                numbers.add(n)
            previous = item
    return numbers


def _clean(text):
    return (text or "").replace("\x00", "").encode("utf-8", "replace").decode("utf-8")


def document(db, asset, path, suffix):
    """Read an authorized asset. Index rows omit blank pages, including trailing ones."""
    if suffix in PLAIN:
        data = plain_text(path, length=MAX_CHARS + 1)
        return {1: _clean(data[:MAX_CHARS])}, 1, len(data) > MAX_CHARS
    state = db.scalar(select(documents.c.state).where(documents.c.asset_id == asset.id, ready()))
    entries = dict(db.execute(select(pages.c.page, pages.c.body).where(
        pages.c.asset_id == asset.id).order_by(pages.c.page)).all()) if state else {}
    count = None
    if binary_slides(asset):
        if not state:
            raise ValueError("slides not ready")
        return entries, None, state != "ready"
    if suffix == ".pdf":
        try:
            with path.open("rb") as stream:
                count = len(PdfReader(stream).pages)
        except (PyPdfError, ValueError, OSError, KeyError):
            if not entries:
                raise ValueError("unreadable PDF") from None
    elif suffix == ".pptx":
        from .library_index import _slide_order
        with ZipFile(path) as archive:
            count = len(_slide_order(archive))
    if not state:
        # The upload may be newer than its index. Keep the same safety bounds
        # as the indexer and retain page numbers even for pure vector graphics.
        left = MAX_CHARS
        incomplete = False
        try:
            for i, body in enumerate(islice(extract(path, suffix), 6001), 1):
                if i > 6000 or left <= 0:
                    return entries, count, True
                plain = _clean(body)
                incomplete |= body is None or len(plain) > left
                if plain.strip():
                    entries[i] = plain[:left]
                    left -= len(entries[i])
        except (PyPdfError, BadZipFile, ValueError, KeyError, OSError):
            incomplete = True
        return entries, count, incomplete
    return entries, count, state != "ready"


def prepare_document(db, row, asset, path, suffix, query):
    entries, count, partial = document(db, asset, path, suffix)
    if partial:
        row["partial_index"] = True
    if suffix in PLAIN and suffix not in TEXT:
        row["text"] = entries.get(1, "")
        return []
    if count is not None and suffix in PAGED:
        row["pages"] = count
    wanted = requested_pages(query, count or max(entries, default=0)) if suffix in PAGED else set()
    # Include context on both sides when it fits. Page requests are priorities,
    # never an excuse to throw away the rest of a chapter.
    if wanted:
        row["requested_pages"] = sorted(wanted)
    row["excerpts"] = [{"page": p, "text": text} for p, text in entries.items() if text]
    if suffix != ".pdf" or not count:
        return []
    blanks = set(range(1, count + 1)) - entries.keys()
    if blanks:
        row["pages_without_text"] = sorted(blanks)
    return sorted(wanted & blanks) + sorted(wanted - blanks) + sorted(blanks - wanted)


def _cost(item):
    return len(item["text"]) + 32  # include a page label in the shared budget


def allocate_text(rows, budget):
    def size(row):
        return sum(map(_cost, row.get("excerpts", ()))) + len(row.get("text", "")) + len(row.get("ocr", ""))
    sizes = list(map(size, rows))
    for row, total, limit in zip(rows, sizes, shares(sizes, budget)):
        if total <= limit:
            continue
        row["truncated"] = True
        for key in ("text", "ocr"):
            if key in row:
                row[key] = bounded(row[key], limit)
        if "excerpts" not in row:
            continue
        wanted = set(row.get("requested_pages", ()))
        priority = [p for p in row["excerpts"] if p["page"] in wanted]
        other = [p for p in row["excerpts"] if p["page"] not in wanted]
        remaining = limit - sum(map(_cost, priority))
        # Sample across the whole file, not just a prefix. Fill the available
        # budget with complete pages wherever possible.
        if remaining > 0 and other:
            amount = min(len(other), max(1, remaining * len(other) // sum(map(_cost, other))))
            priority.extend(other[round(i * (len(other) - 1) / max(1, amount - 1))] for i in range(amount))
        row["excerpts"] = []
        for page, allowed in zip(priority, shares(list(map(_cost, priority)), limit)):
            if allowed <= 32:
                continue
            if allowed < _cost(page):
                page = {**page, "text": bounded(page["text"], allowed - 32), "truncated": True}
            row["excerpts"].append(page)
        row["excerpts"].sort(key=lambda p: p["page"])
