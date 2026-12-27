"""Resumable OCR of image-only PDF pages. Use the existing low-priority worker.

A lease covers one page. A PDF, a slow recognizer and a crash cannot permanently
occupy the queue. An upload always takes priority over the next scan.
"""
import csv
import io
import logging
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
from uuid import uuid4

from pypdf import PdfReader
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert

from .db import Asset, sessions
from .library_index import CJK_GAP, MAX_CHARS, REVISION, page_pairs
from .library_schema import documents, pages, scans

log = logging.getLogger(__name__)
ACTIVE = ("empty", "ready", "partial")
RENDER_TIMEOUT, OCR_TIMEOUT = 18, 35
UNCERTAIN = "〔不清〕"
_previews = threading.BoundedSemaphore(2)


def preview(asset_id, number):
    """Render a single page on demand. No remote calls or persistent image copies."""
    from fastapi import HTTPException
    if not _previews.acquire(timeout=.8):
        raise HTTPException(503, "原页预览繁忙，仍可以阅读摘录。")
    try:
        path = Path(os.environ["FILE_ROOT"]) / asset_id
        result = subprocess.run([sys.executable, "-m", "learning.scan_render", str(path), str(number), "--preview"],
                                timeout=8, capture_output=True, check=True)
        if result.stdout.startswith(b"\x89PNG\r\n\x1a\n"):
            return result.stdout
    except (subprocess.SubprocessError, OSError):
        pass
    finally:
        _previews.release()
    raise HTTPException(422, "暂时无法预览原页，仍可以阅读摘录。")


def enqueue(db, asset_id, pending):
    db.execute(delete(scans).where(scans.c.asset_id == asset_id))
    if pending:
        db.execute(scans.insert().values(asset_id=asset_id, pending=pending, recognized=0, skipped=0,
                                        attempts=0, after=0, updated=int(time.time()*1000)))


def claim():
    now, d, q = int(time.time()), documents.c, scans.c
    with sessions.begin() as db:
        job = db.execute(select(scans).join(documents, d.asset_id == q.asset_id).join(
            Asset, Asset.id == d.asset_id).where(~Asset.internal_snapshot,
            d.revision == REVISION, d.state.in_(ACTIVE), q.after <= now,
            or_(q.pending.is_(None), func.cardinality(q.pending) > 0))
            .order_by(q.updated, q.asset_id).limit(1).with_for_update(of=scans, skip_locked=True)).mappings().first()
        if not job:
            return None
        lease = str(uuid4())
        db.execute(update(scans).where(q.asset_id == job.asset_id)
                   .values(lease=lease, after=now+90, attempts=job.attempts+1))
        return {**job, "lease": lease, "attempts": job.attempts+1}


def missing(path, asset_id):
    """Only pre-upgrade documents need this inventory."""
    with sessions() as db:
        existing = set(db.scalars(select(pages.c.page).where(pages.c.asset_id == asset_id)))
    with path.open("rb") as stream:
        pdf = PdfReader(stream)
        if pdf.is_encrypted:
            return []
        return [i+1 for i in range(min(len(pdf.pages), 6000))
                if i+1 not in existing and pdf.pages[i].images]


def confident_text(tsv):
    lines, accepted, total = {}, 0, 0
    reader = csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE)
    for row in reader:
        token = (row.get("text") or "").strip().replace("\x00", "")
        if row.get("level") != "5" or not token:
            continue
        key = tuple(row.get(k) for k in ("block_num", "par_num", "line_num"))
        line = lines.setdefault(key, [])
        total += 1
        if float(row["conf"]) >= 60:
            line.append(token)
            accepted += 1
        elif not line or line[-1] != UNCERTAIN:
            line.append(UNCERTAIN)
    if not total or accepted/total < .4:
        return ""
    text = CJK_GAP.sub("", " ".join(" ".join(line) for line in lines.values()))
    if len(re.findall(r"[A-Za-z\u3400-\u9fff]", text.replace(UNCERTAIN, ""))) < 6:
        return ""
    return text[:16000]


def recognize(path, number, pdf=None):
    # Never send private scans to a model, a new account, or an OCR service.
    frame = subprocess.run([sys.executable, "-m", "learning.scan_render", "-" if pdf else str(path), str(number)],
        input=pdf, timeout=RENDER_TIMEOUT, check=True, capture_output=True)
    if not frame.stdout.startswith(b"P5\n"):
        raise ValueError("render failed")
    result = subprocess.run(["tesseract", "stdin", "stdout", "-l", "chi_sim+eng", "--psm", "3", "tsv"],
        input=frame.stdout, capture_output=True, timeout=OCR_TIMEOUT, check=True,
        env={**os.environ, "OMP_THREAD_LIMIT": "1"})
    return confident_text(result.stdout.decode("utf-8", "replace"))


def finish(job, body="", *, inventory=None, error=False):
    aid, lease, pending = job["asset_id"], job["lease"], job["pending"]
    now = time.time()
    with sessions.begin() as db:
        d, q = documents.c, scans.c
        doc = db.execute(select(d.state).join(Asset, Asset.id == d.asset_id).where(
            d.asset_id == aid, d.revision == REVISION, d.state.in_(ACTIVE), ~Asset.internal_snapshot)
            .with_for_update(of=documents)).first()
        valid = (q.asset_id == aid) & (q.lease == lease)
        if not doc or not db.scalar(select(q.asset_id).where(valid).with_for_update()):
            return
        change = dict(lease=None, after=0, updated=int(now*1000), attempts=0)
        if error and job["attempts"] < 2:
            change.update(after=int(now)+30, attempts=job["attempts"])
        elif pending is None:
            change.update(pending=inventory or [], skipped=int(error))
        else:
            # A page that already has usable native text is not a failed scan.
            preserved_native = False
            if body:
                old = db.scalar(select(pages.c.body).where(pages.c.asset_id == aid, pages.c.page == pending[0]))
                if old:
                    # Keep digital headings, and do not flag them as OCR when no new text was found.
                    if len(body) <= len(old) + 10:
                        preserved_native = True
                        body = ""
                    elif old not in body:
                        body = old + " " + body
                used = (db.scalar(select(func.sum(func.char_length(pages.c.body))).where(
                    pages.c.asset_id == aid)) or 0) - len(old or "")
                body = body[:max(0, MAX_CHARS-used)]
                if used+len(body) >= MAX_CHARS:
                    change["skipped"] = q.skipped + len(pending)-1
                    pending = pending[:1]
            if body:
                folded = CJK_GAP.sub("", body).casefold()
                fields = dict(body=body, folded=folded, pairs=page_pairs(folded), ocr=True)
                written = db.scalar(insert(pages).values(asset_id=aid, page=pending[0], **fields)
                    .on_conflict_do_update(index_elements=[pages.c.asset_id, pages.c.page], set_=fields,
                                           where=~pages.c.ocr).returning(pages.c.page))
                if written is not None:
                    change["recognized"] = q.recognized + 1
                    # Preserve uncertainty, even when every page produced text.
                    db.execute(update(documents).where(d.asset_id == aid).values(state="partial"))
            elif not preserved_native:
                change["skipped"] = change.get("skipped", q.skipped) + 1
            change["pending"] = pending[1:]
        db.execute(update(scans).where(valid).values(**change))


def run_one():
    job = claim()
    if not job:
        return False
    path = Path(os.environ["FILE_ROOT"]) / job["asset_id"]
    pending = job["pending"]
    inventory, body = None, ""
    try:
        if pending is None:
            inventory = missing(path, job["asset_id"])
        else:
            with sessions() as db:
                preview = db.scalar(select(documents.c.preview).where(documents.c.asset_id == job["asset_id"]))
            body = recognize(path, pending[0], preview)
    except Exception as error:
        log.warning("scan unavailable type=%s attempt=%s", type(error).__name__, job["attempts"])
        finish(job, error=True)
    else:
        finish(job, body, inventory=inventory)
    return True
