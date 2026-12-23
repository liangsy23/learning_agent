"""Reissue only currently readable links, including pre-0031 analysis rows."""
from collections import defaultdict
import re
from uuid import NAMESPACE_URL, uuid5

from fastapi import HTTPException

from .lesson_marks import lesson_asset


def links(db, owner, lesson, recording_id, evidence):
    visible = {}
    seen = set()
    for entry in evidence or []:
        item = dict(entry)
        key = item.get("material_id")
        if not key:
            yield item
            continue
        if key not in visible:
            try:
                asset = lesson_asset(db, owner, lesson, key)
                visible[key] = (asset.course_id, asset.lesson_id)
            except HTTPException:
                visible[key] = None
        if (lesson.cancelled or not visible[key] or item.get("file_revision", key) != key
                or item.get("course_at_capture", visible[key][0]) != visible[key][0]
                or item.get("lesson_at_capture", visible[key][1]) != visible[key][1]):
            continue
        match = re.search(r"(\d+)$", item.get("chapter") or "")
        page = item.get("page") or (int(match[1]) if match else 1)
        if type(page) is not int or page < 1:
            continue
        identity = f"{recording_id}:{item['segment']}:{key}:{page}:{item.get('material_quote', '')}"
        if identity not in seen:
            seen.add(identity)
            yield dict(item, page=page, file_revision=key,
                       link_id=str(uuid5(NAMESPACE_URL, "learning:audio:" + identity)))


def by_segment(db, owner, lesson, recording):
    grouped = defaultdict(list)
    for item in links(db, owner, lesson, recording.id, recording.evidence):
        grouped[item["segment"]].append(item)
    return grouped
