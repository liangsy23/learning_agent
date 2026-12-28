"""Preview current course evidence. Explain only after explicit review of what may leave the backend."""

import hashlib
import hmac
import json
import re
import time
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from . import ink_materials, ink_progress, ink_teacher, ink_university, study_progress
from .auth import Db, Principal
from .ink_review import review_transcript
from .visual_study import provider

router = APIRouter(prefix="/api/workspace/ink-solve", tags=["ink-solve"])


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    transcript: str = Field(min_length=1, max_length=4096)
    asset: UUID | None = None
    page: int | None = Field(default=None, strict=True, ge=1, le=100000)
    course_id: UUID | None = None
    keyword: str = Field(default="", max_length=80)


class Explanation(Question):
    token: str = Field(pattern=r"^[a-f0-9]{64}$")
    allow_general: bool = Field(default=False, strict=True)


def knowledge_terms(review, keyword):
    """Use rule labels for symbolic work and subject phrases for open-ended questions."""
    if keyword:
        return list(dict.fromkeys(t for t in re.split(r"[\s,，;；、]+", keyword) if t))[:6]
    question = review["rows"][0]["text"]
    topic = review.get("topic")
    if not topic:
        kind, _ = ink_university.identify(review["rows"] + [{"text": ""}])
        topic = ink_university.TOPICS.get(kind)
    if not topic and review["status"] != "uncertain":
        return ["一元一次方程", "等式", "移项"]
    if not topic:
        return ink_materials.question_terms(question)
    # Prioritize the verified method over a generic heading such as 求导.
    steps = (review["issues"] or [review])[0].get("steps", [])
    terms = [s["heading"] for s in steps if s.get("heading", "").endswith(("法则", "公式"))]
    related = {
        "求导": ["导数", "求导法则"],
        "极限": ["重要极限"] if re.search(r"sin|cos", question) else [],
        "秩": ["矩阵的秩", "矩阵秩", "初等行变换"],
        "方程组": ["线性方程组", "增广矩阵", "消元法"],
        "行最简形": ["初等行变换"],
        "不定积分": ["原函数", "积分常数"],
        "定积分": ["牛顿莱布尼茨公式", "微积分基本定理"],
    }
    return list(dict.fromkeys([*terms, topic, *related.get(topic, [])]))[:6]


def prepare(db, owner, body, review=None):
    if study_progress.restricted(db, owner, int(time.time())):
        raise HTTPException(409, "考核期间暂停教材解题，结束后可以再来复盘。")
    asset = str(body.asset) if body.asset else None
    requested = str(body.course_id) if body.course_id else None
    review = review or review_transcript(body.transcript)
    if not review["rows"]:
        raise HTTPException(422, "请先输入题目。")
    terms = knowledge_terms(review, body.keyword)
    text = body.keyword or review["rows"][0]["text"]
    course = ink_materials.resolve_course(db, owner, requested, asset, text, terms)
    cid = course["id"] if course else None
    sources = ink_materials.material_sources(db, owner, cid, asset, body.page, text, terms)
    progress = []
    if cid:
        context = ink_progress.lesson_context(db, owner, cid, text, terms)
        sources = [*sources, *context["sources"]]
        progress = context["progress"]
    try:
        from . import terra
        target = terra.target(owner) or provider()
    except HTTPException:
        target = None
    # These short aliases are local to one question. Never send student IDs, file
    # names, URLs, raw media, or course/recording UUIDs to the text model.
    preview = {
        "course": course,
        "terms": terms,
        "progress": progress,
        "sources": [dict(item, id=f"S{i}") for i, item in enumerate(sources, 1)],
        "review": review,
        "provider": {"model": target[1], "local": target[0].host == "127.0.0.1"} if target else None,
    }
    # A stateless change detector, not a substitute for authorizing and reading
    # the sources again. A moved page, edited transcript or provider change needs a new preview.
    fingerprint = [
        owner,
        body.model_dump(mode="json", include=set(Question.model_fields)),
        str(target[0]) if target else None,
        preview,
    ]
    preview["token"] = hashlib.sha256(json.dumps(fingerprint, sort_keys=True).encode()).hexdigest()
    return preview, target


@router.post("/preview")
def preview(body: Question, user: Principal, db: Db, response: Response):
    response.headers["Cache-Control"] = "no-store"
    view, _ = prepare(db, user.id, body)
    courses = ink_materials.course_options(db, user.id, body.asset)
    books = ink_materials.loose_books(db, user.id)
    locked = bool(
        body.asset and len(courses) == 1 and view["course"] and all(b["id"] != str(body.asset) for b in books)
    )
    return dict(view, courses=courses, books=books, locked=locked)


@router.post("")
def solve(body: Explanation, user: Principal, db: Db, response: Response):
    response.headers["Cache-Control"] = "no-store"
    view, target = prepare(db, user.id, body)
    if not hmac.compare_digest(view["token"], body.token):
        raise HTTPException(409, "题目、资料或进度已更新，请重新查找并确认。")
    if not target:
        raise HTTPException(503, "解题模型暂不可用。仍可查看原文或使用公式验算。")
    if not view["sources"] and not body.allow_general:
        raise HTTPException(409, "没有匹配的原文，请调整关键词或明确选择使用通用知识。")
    if view["sources"] and body.allow_general:
        raise HTTPException(409, "已查到可用资料，请重新确认解题方式。")
    # End the read transaction before waiting on the external provider.
    if study_progress.restricted(db, user.id, int(time.time())):
        raise HTTPException(409, "考核期间暂停教材解题，结束后可以再来复盘。")
    db.commit()
    answer = ink_teacher.explain(view, target)
    # A long-running explanation may outlive a source, consent or exam state.
    # Reuse only local computation over this immutable transcript.
    current, _ = prepare(db, user.id, body, review=view["review"])
    if not hmac.compare_digest(current["token"], body.token):
        raise HTTPException(409, "解题期间资料或进度已更新，请重新查找并确认。")
    return answer
