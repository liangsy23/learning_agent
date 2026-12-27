"""Only generated WAV silence and invented teaching examples, always rolled back."""

from datetime import datetime, timezone
import hashlib
import time
from types import SimpleNamespace
import wave

import pytest
from sqlalchemy import delete, update
from sqlalchemy.orm import Session

from learning.advice_schema import preferences
from learning.assessment_scope import assessments
from learning.classroom_schema import courses, lessons, personal_evidence, recordings, terms
from learning.db import Asset, InkPractice, User, engine, uid
from learning.evidence_schema import changes
from learning.ink_progress import lesson_context
from learning.workspace_schema import activities


EMPTY = {"sources": [], "progress": []}


@pytest.fixture
def world(tmp_path, monkeypatch):
    if (engine.url.host, engine.url.port) != ("127.0.0.1", 55437):
        pytest.skip("Use the isolated local PostgreSQL instance")
    monkeypatch.setenv("FILE_ROOT", str(tmp_path))
    audio = tmp_path / "recordings"
    audio.mkdir()
    now = int(time.time())
    with engine.connect() as conn:
        tx = conn.begin()
        try:
            with Session(bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False) as db:
                owner, peer = uid(), uid()
                db.add_all([User(id=u, name=uid(), password_hash="no-login") for u in (owner, peer)])
                db.flush()

                def make_course(user):
                    term, course, lesson = uid(), uid(), uid()
                    db.execute(terms.insert().values(owner=user, id=term, name=uid()))
                    db.execute(courses.insert().values(owner=user, id=course, term_id=term, name="微积分"))
                    db.execute(
                        lessons.insert().values(
                            id=lesson,
                            course_id=course,
                            owner=user,
                            starts=now - 3600,
                            ends=now - 600,
                            cancelled=False,
                            chapter="课表文字不等于已学内容",
                        )
                    )
                    return course, lesson

                course, lesson = make_course(owner)
                other, elsewhere = make_course(owner)
                foreign, theirs = make_course(peer)
                yield SimpleNamespace(
                    db=db,
                    owner=owner,
                    peer=peer,
                    audio=audio,
                    course=course,
                    lesson=lesson,
                    other=other,
                    elsewhere=elsewhere,
                    foreign=foreign,
                    theirs=theirs,
                )
        finally:
            tx.rollback()


def add_audio(w, texts, *, lesson=None, user=None, status="ready"):
    key = uid()
    path = w.audio / key
    with wave.open(str(path), "wb") as stream:
        stream.setparams((1, 2, 16000, 0, "NONE", ""))
        stream.writeframes(b"\x00" * 32000 * (len(texts) + 1))
    size = path.stat().st_size
    parts = [
        dict(text=text, start_ms=i * 1000 + 200, end_ms=i * 1000 + 950) if isinstance(text, str) else text
        for i, text in enumerate(texts)
    ]
    w.db.execute(
        recordings.insert().values(
            owner=user or w.owner,
            id=key,
            lesson_id=lesson or w.lesson,
            size=size,
            received=size,
            status=status,
            segments=parts,
            sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        )
    )
    return key


def add_quiz(w, question="定积分练习", *, course=None, correct=False, assistance="none", stale=False):
    key, at = uid(), int(time.time() * 1000) - 1000
    w.db.execute(
        activities.insert().values(
            owner=w.owner,
            id=key,
            source={"course_id": course or w.course},
            kind="quiz",
            product={"question": question, "options": ["隐私选项", "其他选项"], "version": 2},
            answer={
                "correct": correct,
                "choice": 0,
                "assistance": assistance,
                "version": 1 if stale else 2,
                "reason": "私人解题过程",
            },
            answered_at=at,
            touched_at=at,
            created=at - 100,
        )
    )
    return key


def read(w, text="定积分", words=None):
    return lesson_context(w.db, w.owner, w.course, text, [text] if words is None else words)


def test_exact_same_course_playable_transcript_only(world):
    w = world
    long_line = "前文" * 160 + "定 积 分用上下限代入原函数。" + "后文" * 80
    key = add_audio(w, ["无关内容", long_line], status="transcribed")
    add_audio(w, ["定积分，另一个人的课堂"], user=w.peer, lesson=w.theirs)
    add_audio(w, ["定积分，错误归属"], user=w.peer)
    add_audio(w, ["定积分，同名课程的另一个学期"], lesson=w.elsewhere)
    result = read(w)
    (source,) = result["sources"]
    assert set(source) == {"kind", "recording", "lesson", "start_ms", "end_ms", "title", "quote"}
    assert source["kind"] == "recording" and source["recording"] == key and source["lesson"] == w.lesson
    assert (source["start_ms"], source["end_ms"]) == (1200, 1950)
    assert "定 积 分" in source["quote"] and source["quote"] in long_line and len(source["quote"]) <= 260
    assert lesson_context(w.db, w.owner, w.foreign, "定积分", ["定积分"]) == EMPTY
    assert lesson_context(w.db, w.peer, w.course, "定积分", ["定积分"]) == EMPTY
    assert read(w, "级数") == EMPTY
    w.db.execute(update(lessons).where(lessons.c.id == w.lesson).values(cancelled=True))
    assert read(w) == EMPTY


def test_missing_audio_bad_timing_or_unfinished_asr_are_not_sources(world):
    w = world
    text = "明确说明定积分规则。"
    key = add_audio(w, [text])
    assert read(w)["sources"][0]["recording"] == key
    (w.audio / key).unlink()
    key = add_audio(w, [text])
    (w.audio / key).write_bytes(b"not-a-wave")
    key = add_audio(w, [text])
    w.db.execute(update(recordings).where(recordings.c.id == key).values(received=12))
    for status in ("failed", "queued", "uploading"):
        add_audio(w, [text], status=status)
    add_audio(
        w,
        [
            None,
            {},
            {"text": text, "start_ms": 1, "end_ms": 1},
            {"text": text, "start_ms": -1, "end_ms": 4},
            {"text": text, "start_ms": 5, "end_ms": 300000},
            {"text": text, "start_ms": True, "end_ms": 7},
        ],
    )
    assert read(w) == EMPTY


def test_unique_ranked_sources_and_no_generic_question_matches(world):
    w = world
    add_audio(
        w,
        [
            "定积分基础",
            "定积分基础",
            "这个例子说明定积分",
            "定积分与面积",
            "用定积分计算曲边梯形的面积",
            "using a measurement",
        ],
    )
    result = read(w, "定积分", ["定积分", "曲边梯形"])
    assert len({s["quote"] for s in result["sources"]}) == 3
    assert "曲边梯形" in result["sources"][0]["quote"]
    assert read(w, "sin") == EMPTY
    assert read(w, "解题") == EMPTY


def test_keep_course_keywords_distinct_and_skip_unsuitable_quotes(world):
    add_audio(world, ["定积分", "不定积分需要写出积分常数。", "定积分讲义联系邮箱是 study@example.invalid。"])
    assert read(world) == EMPTY
    assert read(world, "不定积分", ["正弦极限"]) == EMPTY
    (source,) = read(world, "不定积分")["sources"]
    assert source["quote"] == "不定积分需要写出积分常数。"


def test_progress_uses_live_marks_and_verified_facts_without_raw_history(world):
    w = world
    key = add_audio(w, ["定积分表示有向面积。"])
    mark = uid()
    w.db.execute(
        personal_evidence.insert().values(
            id=mark, owner=w.owner, recording_id=key, segment=0, kind="student_question"
        )
    )
    add_quiz(w, "另一个知识点")
    add_quiz(w, course=w.other)
    add_quiz(w, stale=True)
    attempt = add_quiz(w, "定积分考题含私有文字", assistance="hint")
    material = Asset(
        id=uid(), owner=w.owner, name="私人文件名", size=100, course_id=w.course, lesson_id=w.lesson
    )
    w.db.add(material)
    w.db.flush()
    w.db.add(
        InkPractice(
            owner=w.owner,
            id=uid(),
            asset=material.id,
            fingerprint="0" * 64,
            kinds=["definite"],
            current_kind="definite",
            revision=1,
            passed=0,
            due_at=datetime.now(timezone.utc),
        )
    )
    w.db.flush()
    facts = read(w)["progress"]
    assert len(facts) == 4
    assert "标记过疑问" in str(facts) and "易错" in str(facts)
    assert "1 次作答有 1 次答错" in str(facts) and "帮助" in str(facts)
    assert all(len(text) <= 90 for text in facts)
    assert not any(token in str(facts) for token in ("答对", "掌握", "私", "选项", attempt, w.owner))
    w.db.execute(
        changes.insert().values(
            owner=w.owner,
            evidence_id="quiz:" + attempt,
            revision=1,
            at_ms=int(time.time() * 1000),
            pinned=False,
            correction={"kind": "withdraw"},
        )
    )
    w.db.execute(delete(personal_evidence).where(personal_evidence.c.id == mark))
    material.course_id = w.other
    w.db.flush()
    assert len(read(w)["progress"]) == 1
    w.db.execute(delete(recordings).where(recordings.c.id == key))
    assert read(w) == EMPTY


def test_history_disabled_and_active_assessment_exclude_context(world):
    w = world
    add_audio(w, ["定积分与面积"])
    add_quiz(w)
    assert read(w)["progress"]
    w.db.execute(preferences.insert().values(owner=w.owner, settings={"personal_history": False}))
    assert read(w) == EMPTY
    w.db.execute(delete(preferences).where(preferences.c.owner == w.owner))
    w.db.execute(
        assessments.insert().values(id=uid(), owner=w.owner, course_id=w.course, declaration="独立完成")
    )
    assert read(w) == EMPTY
