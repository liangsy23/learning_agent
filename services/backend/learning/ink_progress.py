"""Read-only classroom context for a single course. No profile or answer text is returned."""

import os
from pathlib import Path
import re
import time
from uuid import UUID
import wave

from sqlalchemy import or_, select

from .attempt_evidence import personal_history
from .classroom_schema import courses, lessons, personal_evidence, recordings, terms as semesters
from .db import Asset, InkPractice
from .ink_university import TOPICS
from .lesson_marks import teaching_held
from .study_progress import DAY, progress
from .study_retrieval import CJK_GAP, MODIFIERS, excerpt, topics
from .workspace_schema import activities


# Omit a sensitive passage instead of redacting it and calling it verbatim.
_PRIVATE = re.compile(
    r"[\w.+-]+@[\w.-]+\.\w+|(?<!\d)1[3-9]\d{9}(?!\d)|"
    r"(?:密码|身份证号|学号|手机号|密钥)\s*[:：是为]|(?:sk|ghp)[-_][\w-]{16,}",
    re.I,
)


def _duration(recording, size):
    """Check the actual playback target. A migrated transcript may outlive its WAV."""
    root = os.getenv("FILE_ROOT")
    if not root:
        return 0
    try:
        if str(UUID(recording)) != recording:
            return 0
        path = Path(root) / "recordings" / recording
        if path.is_symlink() or not path.is_file() or path.stat().st_size != size:
            return 0
        with wave.open(str(path), "rb") as audio:
            if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) != (1, 2, 16000):
                return 0
            frames = audio.getnframes()
            if 2 * frames + 44 <= size:
                return frames * 1000 // 16000
    except (ValueError, OSError, EOFError, wave.Error):
        pass
    return 0


def _patterns(text, supplied, course):
    ignored = MODIFIERS | {
        "答案",
        "这题",
        "题目",
        "解题",
        "举例",
        "解法",
        "求解",
        "学习",
        "本题",
        "如何",
        "根据",
        "本课",
        "课堂",
        "课本",
        "使用",
        "老师",
        "已知",
        course.casefold(),
    }
    words = {}
    # A deliberately narrowed keyword takes precedence over the full question.
    for word in supplied[:16] or topics(text, course):
        word = CJK_GAP.sub("", word.strip()).casefold()
        if word in ignored or not re.fullmatch(r"[a-z0-9\u3400-\u9fff]{2,40}", word) or word.isdigit():
            continue
        # In particular, "sin" must not match "using".
        pattern = rf"(?<![a-z0-9]){word}(?![a-z0-9])" if word.isascii() else re.escape(word)
        if word.startswith("定积分"):
            pattern = r"(?<!不)" + pattern
        words[word] = re.compile(pattern)
    return words


def _matches(text, patterns):
    folded = CJK_GAP.sub("", text).casefold()
    return [key for key, pattern in patterns.items() if pattern.search(folded)]


def _clips(db, owner, course_id, patterns):
    r, l = recordings.c, lessons.c
    query = (
        select(r.id, r.lesson_id, r.size, r.segments)
        .join(lessons, l.id == r.lesson_id)
        .where(
            r.owner == owner,
            l.owner == owner,
            l.course_id == course_id,
            ~l.cancelled,
            r.status.in_(("transcribed", "ready")),
            r.received == r.size,
            r.size > 44,
            r.error.is_(None),
        )
        .order_by(l.starts.desc(), r.id)
        .execution_options(yield_per=8)
    )
    best = {}
    for row in db.execute(query):
        if not isinstance(row.segments, list):
            continue
        duration = None
        for i, part in enumerate(row.segments):
            if not isinstance(part, dict) or not isinstance(part.get("text"), str):
                continue
            start, end = part.get("start_ms"), part.get("end_ms")
            if type(start) is not int or type(end) is not int or not 0 <= start < end:
                continue
            matches = _matches(part["text"], patterns)
            if not matches:
                continue
            if duration is None:
                duration = _duration(row.id, row.size)
            if not duration:
                break
            if end > duration:
                continue
            # Always slice one real ASR utterance. Do not stitch together distant
            # words, quote a lesson plan or estimate word timestamps.
            quote = excerpt(part["text"], max(matches, key=len), size=260)["excerpt"]
            hits = _matches(quote, patterns)
            if not hits or len(quote.strip()) < 4 or quote in best or _PRIVATE.search(quote):
                continue
            source = dict(
                kind="recording",
                recording=row.id,
                lesson=row.lesson_id,
                start_ms=start,
                end_ms=end,
                title=f"课堂录音 · 第 {i + 1} 段",
                quote=quote,
            )
            best[quote] = (sum(len(h) ** 2 for h in hits), source, i)
            if len(best) > 3:
                # Keep recent recordings first for ties.
                del best[min(reversed(best), key=lambda k: best[k][0])]
    return sorted(best.values(), key=lambda entry: -entry[0])


def _quiz_fact(db, owner, course_id, patterns):
    now = int(time.time())
    # Use the same live permissions, versioning, assistance and withdrawals as
    # the study dashboard. Only the aggregate is eligible for the solver.
    recent = progress(db, owner, now, {course_id: {}}, course=course_id)
    facts = {
        r["id"]: r
        for r in recent["history"]
        if r["course_id"] == course_id
        and r["state"] not in ("disputed", "withdrawn")
        and (now - 30 * DAY) * 1000 <= r["at"] < (now + 1) * 1000
    }
    if not facts:
        return None
    a = activities.c
    query = select(a.id, a.product["question"].as_string()).where(a.owner == owner, a.id.in_(facts))
    rows = [facts[key] for key, question in db.execute(query) if question and _matches(question, patterns)]
    if not rows:
        return None
    wrong = sum(not r["correct"] for r in rows)
    assisted = sum(r["state"] in ("assisted", "guess") for r in rows)
    detail = f"其中 {assisted} 次用过帮助或标为猜答。" if assisted else ""
    return f"近 30 天本课相关练习记录中，{len(rows)} 次作答有 {wrong} 次答错。{detail}"


def _confirmed(db, owner, course_id, patterns):
    labels = {**TOPICS, "transpose": "移项", "equivalence": "等式变形", "extra_roots": "增根"}
    matched = {kind for kind, title in labels.items() if _matches(title, patterns)}
    if not matched:
        return None
    l = lessons.c
    query = (
        select(InkPractice.kinds)
        .join(Asset, InkPractice.asset == Asset.id)
        .outerjoin(lessons, l.id == Asset.lesson_id)
        .where(
            InkPractice.owner == owner,
            Asset.owner == owner,
            Asset.course_id == course_id,
            ~Asset.internal_snapshot,
            or_(Asset.lesson_id.is_(None), (l.owner == owner) & (l.course_id == course_id) & ~l.cancelled),
        )
    )
    names = {labels[k] for kinds in db.scalars(query) for k in kinds if k in matched}
    if names:
        return "你在本课资料中确认过的易错点有" + "、".join(sorted(names)[:3]) + "。"


def lesson_context(db, owner, course_id: str, text: str, terms: list[str]) -> dict:
    result = {"sources": [], "progress": []}
    if not course_id:
        return result
    with db.no_autoflush:
        name = db.scalar(
            select(courses.c.name)
            .join(semesters, semesters.c.id == courses.c.term_id)
            .where(
                courses.c.id == course_id,
                courses.c.owner == owner,
                semesters.c.owner == owner,
                ~teaching_held(owner, course_id),
            )
        )
        if not name or not personal_history(db, owner):
            return result
        patterns = _patterns(text, terms, name)
        if not patterns:
            return result
        clips = _clips(db, owner, course_id, patterns)
        facts = result["progress"]
        if clips:
            result["sources"] = [source for _, source, _ in clips]
            facts.append("本课录音提到过相关内容，讲授范围以所附原声为准。")
            e = personal_evidence.c
            marks = set(
                db.execute(
                    select(e.recording_id, e.segment).where(
                        e.owner == owner,
                        e.kind == "student_question",
                        e.recording_id.in_([s["recording"] for s in result["sources"]]),
                    )
                )
            )
            if any((source["recording"], i) in marks for _, source, i in clips):
                facts.append("你曾在上述相关录音中标记过疑问。")
        for fact in (_confirmed(db, owner, course_id, patterns), _quiz_fact(db, owner, course_id, patterns)):
            if fact:
                facts.append(fact)
    return result
