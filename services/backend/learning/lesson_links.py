"""Reissue only currently readable links, including pre-0031 analysis rows."""
from collections import defaultdict
import re
from uuid import NAMESPACE_URL, uuid5

from fastapi import HTTPException
from sqlalchemy import select

from .lesson_marks import check_teaching, lesson_asset
from .lesson_requirements import ACTIONS, NEGATIVE, OLD, QUESTION
from .lesson_schema import readings
from .library_index import CJK_GAP

VERB = re.compile("|".join(f"(?:{verb})" for verb in ACTIONS.values()))
EXTRA = "selected_verbatim"


def phrases(quote):
    """Only verbatim, non-generic spans can locate another book. No paraphrases."""
    for text in re.split(r"[，。；,;！!\n]", quote[:600]):
        if QUESTION.search(text) or OLD.search(text) or NEGATIVE.search(text):
            continue
        for start in [0, *(match.start() for match in VERB.finditer(text))]:
            phrase = text[start:].strip()
            if 7 <= len(phrase) <= 120 and len(re.findall(r"[^\W_]", phrase)) >= 7:
                yield phrase


def original_span(body, phrase):
    # A PDF line break can leave a space between ideographs. Return the raw
    # page string including that gap rather than presenting a rewritten quote.
    if phrase in body:
        return phrase
    if phrase in CJK_GAP.sub("", body):
        pattern = r" ?".join(re.escape(char) for char in phrase)
        for match in re.finditer(pattern, body):
            if CJK_GAP.sub("", match[0]) == phrase:
                return match[0]
    return None


def extend(db, owner, lesson, selection, segments, evidence):
    """Build derived links from the saved transcript, without sending books to ASR or the LLM."""
    from .reading_path import ROLES
    from .study_retrieval import _rows

    original = [e for e in evidence if e.get("match") != EXTRA]
    candidates = defaultdict(list)
    for e in original:
        i, quote = e.get("segment"), e.get("quote")
        if type(i) is not int or not 0 <= i < len(segments) or not isinstance(quote, str):
            continue
        if quote not in segments[i]["text"] or segments[i].get("speaker") in ("student", "学生", "learner"):
            continue
        for phrase in set(phrases(quote)):
            candidates[phrase].append(e)
    additions = []
    terms = list(candidates)
    for doc in selection["sources"]:
        key, role = doc["material_id"], doc["role"]
        if key == lesson.material_id or role in ("notice", "syllabus"):
            continue
        hits = {}
        # The index has at most 6,000 physical pages. Check uniqueness in this
        # book before accepting a hit, even when the phrase repeats on other pages.
        for start in range(0, len(terms), 16):
            group = terms[start:start + 16]
            for row in _rows(db, owner, lesson.course_id, key, [t.casefold() for t in group], 6000):
                for phrase in group:
                    if raw := original_span(row.body, phrase):
                        hits[phrase] = (row.page, raw) if phrase not in hits else None
        matched = set()
        for phrase in sorted(hits, key=lambda x: (-len(x), x)):
            if not hits[phrase]:
                continue
            page, raw = hits[phrase]
            for e in candidates[phrase]:
                identity = e["segment"], e["quote"]
                if identity in matched:
                    continue
                matched.add(identity)
                additions.append(dict(topic=e["topic"], segment=e["segment"], quote=e["quote"],
                    material_id=key, file_revision=doc["file_revision"], page=page,
                    chapter=f"{ROLES[role]} · 第 {page} 页", material_quote=raw, match=EXTRA,
                    selection_revision=selection["revision"], course_at_capture=doc["course_at_capture"],
                    lesson_at_capture=doc["lesson_at_capture"]))
    return original + additions


def links(db, owner, lesson, recording_id, evidence):
    from .workspace import evidence_page
    if not evidence or lesson.cancelled:
        return
    try:
        check_teaching(db, owner, lesson.course_id)
    except HTTPException:
        return
    selected = None
    visible = {}
    seen = set()
    for entry in evidence or []:
        item = dict(entry)
        key = item.get("material_id")
        if not key:
            yield item
            continue
        if item.get("match") == EXTRA:
            if selected is None:
                selected = db.execute(select(readings).where(
                    readings.c.lesson_id == lesson.id, readings.c.owner == owner)).mappings().first()
            if (not selected or item.get("selection_revision") != selected.revision
                    or not any(s["material_id"] == key for s in selected.sources)):
                continue
        if key not in visible:
            try:
                asset = lesson_asset(db, owner, lesson, key)
                visible[key] = (asset.course_id, asset.lesson_id)
            except HTTPException:
                visible[key] = None
        if (not visible[key] or item.get("file_revision", key) != key
                or item.get("course_at_capture", visible[key][0]) != visible[key][0]
                or item.get("lesson_at_capture", visible[key][1]) != visible[key][1]):
            continue
        page = evidence_page(item)
        if page is None:
            # Retain the lecture evidence without inventing a physical page
            # from a chapter number.
            yield {k: item[k] for k in ("topic", "segment", "quote", "chapter") if k in item}
            continue
        identity = f"{recording_id}:{item['segment']}:{key}:{page}:{item.get('material_quote', '')}"
        if item.get("match") == EXTRA:
            identity += f":{selected.revision}"
        if identity not in seen:
            seen.add(identity)
            yield dict(item, page=page, file_revision=key,
                       link_id=str(uuid5(NAMESPACE_URL, "learning:audio:" + identity)))


def by_segment(db, owner, lesson, recording):
    grouped = defaultdict(list)
    for item in links(db, owner, lesson, recording.id, recording.evidence):
        grouped[item["segment"]].append(item)
    return grouped
