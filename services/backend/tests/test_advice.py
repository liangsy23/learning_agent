"""Exercise scheduling/recovery with real PostgreSQL locks in an isolated schema."""

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from learning import advice_worker as worker
from learning.advice_api import Change, act, configure, pending
from learning.advice_policy import Settings
from learning.advice_schema import deliveries, jobs, outbox, schedule
from learning.classroom import Slot, cancel, move
from learning.classroom_schema import courses, personal_evidence, recordings, terms
from learning.db import Binding, User, engine
from sqlalchemy import create_engine, select, text, update
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def local(monkeypatch):
    schema = "p4_" + uuid4().hex
    with engine.begin() as conn:
        conn.execute(text("CREATE SCHEMA " + schema))
    test_engine = create_engine(
        engine.url, connect_args={"options": "-csearch_path=" + schema}
    )
    sessions = sessionmaker(test_engine, expire_on_commit=False)
    try:
        with monkeypatch.context() as patch:
            patch.setattr("learning.db.engine", test_engine)
            command.upgrade(
                Config(str(Path(__file__).resolve().parents[1] / "alembic.ini")), "head"
            )
        monkeypatch.setattr(worker, "sessions", sessions)
        yield sessions
    finally:
        test_engine.dispose()
        with engine.begin() as conn:
            conn.execute(text("DROP SCHEMA " + schema + " CASCADE"))


def seed(db, now, marked=True):
    owner, term, course, prior, future, rid = [str(uuid4()) for _ in range(6)]
    user = User(id=owner, name=owner, password_hash="fixture")
    db.add(user)
    db.flush()
    db.add(
        Binding(
            owner=owner,
            qwenpaw="http://" + owner,
            deeptutor="http://" + owner,
            tool_digest=owner,
        )
    )
    db.execute(terms.insert().values(id=term, owner=owner, name="秋"))
    db.execute(
        courses.insert().values(id=course, owner=owner, term_id=term, name="物理")
    )
    for key, start in [(prior, now - 7200), (future, now + 8 * 3600)]:
        db.execute(
            schedule.insert().values(
                id=key,
                owner=owner,
                course_id=course,
                starts=start,
                ends=start + 3600,
                cancelled=False,
                chapter="加速度",
            )
        )
    if marked:
        db.execute(
            recordings.insert().values(
                id=rid,
                lesson_id=prior,
                owner=owner,
                size=100,
                received=100,
                sha256="0" * 64,
                status="ready",
                segments=[{"start_ms": 1200, "end_ms": 3200, "text": "加速度方向"}],
                evidence=[],
            )
        )
        db.execute(
            personal_evidence.insert().values(
                id=str(uuid4()),
                owner=owner,
                recording_id=rid,
                segment=0,
                kind="student_question",
            )
        )
    return user, future, prior


def decision(url, owner, key, data):
    assert data["sources"][0]["quote"] == "加速度方向"
    return worker.Decision(
        action="notify",
        text="回听加速度方向的讲解",
        reason="上节课标记过疑问",
        source=0,
    )


def test_personalized_delivery_recovery_and_actions(local, monkeypatch):
    now = 1893499200
    monkeypatch.setattr("learning.advice_api.time.time", lambda: now)
    with local.begin() as db:
        a, future, _ = seed(db, now)
        b, _, _ = seed(db, now, False)
    with local() as db:
        configure(Settings(quiet_from=0, quiet_to=0, daily_limit=1), a, db)
    with local.begin() as db:
        worker.discover(db, now)
        worker.discover(db, now)
    while worker.evaluate(lambda: now, decision):
        pass
    with local.begin() as db:
        worker.publish(db, now)
        worker.publish(db, now)
        reports = list(db.scalars(select(jobs.c.state).where(jobs.c.owner == b.id)))
        assert reports == ["skipped", "skipped"]
        assert db.query(User).count() == 2
        assert (
            db.scalar(select(deliveries.c.id))
            and len(db.execute(select(deliveries)).all()) == 1
        )
        assert len(db.execute(select(outbox)).all()) == 2
        entry = pending(a, db)[0]
        assert pending(b, db) == []
    with local() as db:
        key = entry["id"]
        with pytest.raises(HTTPException):
            act(key, Change(action="ack", edition=1), b, db)
        db.rollback()
        act(key, Change(action="ack", edition=1), a, db)
        act(key, Change(action="ack", edition=1), a, db)
        assert pending(a, db)[0]["acknowledged"]
        act(key, Change(action="later", edition=1), a, db)
        assert pending(a, db) == []
        with pytest.raises(HTTPException):
            act(key, Change(action="ack", edition=1), a, db)
        db.rollback()
        configure(Settings(quiet_from=0, quiet_to=0, daily_limit=10), a, db)
    now += 3601
    with local.begin() as db:
        worker.publish(db, now)
    with local() as db:
        assert any(m["edition"] == 2 and m["id"] == key for m in pending(a, db))
        act(key, Change(action="ignore", edition=2), a, db)
        cancel(future, a, db)
        assert all(m["id"] != key for m in pending(a, db))


def test_timeout_lease_and_quiet_reschedule(local):
    now = int(datetime(2030, 1, 1, 23, tzinfo=UTC).timestamp())
    with local.begin() as db:
        a, future, _ = seed(db, now)
        worker.discover(db, now)
        db.execute(
            update(jobs).where(jobs.c.kind == "review").values(state="cancelled")
        )
    with local() as db:
        configure(Settings(timezone="UTC", quiet_from=22, quiet_to=6), a, db)

    def fail(*args):
        raise httpx.ReadTimeout("fixture")

    assert worker.evaluate(lambda: now, fail)
    assert not worker.evaluate(lambda: now, decision)
    now += 61
    with local.begin() as db:
        _, stale = worker.claim(db, now)
    assert not worker.evaluate(lambda: now, decision)
    now += 301
    assert worker.evaluate(lambda: now, decision)
    with local.begin() as db:
        worker.publish(db, now)
        assert db.scalar(select(outbox.c.state)) == "scheduled"
        assert db.scalar(select(jobs.c.id).where(jobs.c.lease == stale)) is None
    with local() as db:
        start = datetime.fromtimestamp(now + 7 * 3600, UTC)
        end = datetime.fromtimestamp(now + 8 * 3600, UTC)
        move(future, Slot(starts=start, ends=end), a, db)
    with local.begin() as db:
        worker.discover(db, now)
        assert db.scalar(select(outbox.c.state)) == "cancelled"
    assert worker.evaluate(lambda: now, decision)
    now = int(datetime(2030, 1, 2, 6, tzinfo=UTC).timestamp())
    with local.begin() as db:
        worker.publish(db, now)
        assert len(db.execute(select(deliveries)).all()) == 1
    with local() as db:
        configure(Settings(preview=False), a, db)
        assert "published" not in db.scalars(select(outbox.c.state)).all()


def test_same_class_different_questions_and_model_defer(local):
    now = 1893499200
    with local.begin() as db:
        a, _, _ = seed(db, now)
        b, _, _ = seed(db, now)
        db.execute(
            update(recordings)
            .where(recordings.c.owner == b.id)
            .values(
                segments=[
                    {"start_ms": 2500, "end_ms": 6000, "text": "如何从速度图读出位移"}
                ]
            )
        )
        worker.discover(db, now)
        db.execute(
            update(jobs).where(jobs.c.kind == "review").values(state="cancelled")
        )

    def first(url, owner, key, data):
        if owner == a.id:
            return decision(url, owner, key, data)
        return worker.Decision(
            action="defer", delay_minutes=5, reason="留出自主回顾时间"
        )

    while worker.evaluate(lambda: now, first):
        pass
    with local.begin() as db:
        assert (
            db.scalar(
                select(jobs.c.due).where(jobs.c.owner == b.id, jobs.c.kind == "preview")
            )
            == now + 300
        )
        assert not db.scalar(select(outbox.c.id).where(outbox.c.owner == b.id))

    def later(url, owner, key, data):
        assert owner == b.id
        assert data["sources"][0]["quote"] == "如何从速度图读出位移"
        return worker.Decision(
            action="notify",
            source=0,
            reason="学生标记过速度图的疑问",
            text="回听速度图，画出阴影面积并说明位移",
            channel="inbox",
        )

    now += 300
    assert worker.evaluate(lambda: now, later)
    with local.begin() as db:
        rows = {r.owner: r for r in db.execute(select(outbox)).mappings()}
        assert rows[a.id].body != rows[b.id].body
        assert (
            rows[a.id].citation["recording_id"] != rows[b.id].citation["recording_id"]
        )
        assert rows[b.id].channel == "inbox"


def test_cancel_during_model_request_and_skip_with_evidence(local):
    now = 1893499200
    with local.begin() as db:
        a, future, _ = seed(db, now)
        worker.discover(db, now)

    def changing(url, owner, key, data):
        if data["kind"] == "review":
            return worker.Decision(action="skip", reason="近期已复习过这个内容")
        with local() as db:
            cancel(future, a, db)
        return decision(url, owner, key, data)

    while worker.evaluate(lambda: now, changing):
        pass
    now += 901

    def unexpected(*args):
        pytest.fail("unchanged evidence should reuse the skip decision")

    while worker.evaluate(lambda: now, unexpected):
        pass
    with local.begin() as db:
        assert set(db.scalars(select(jobs.c.state))) == {"skipped", "cancelled"}
        assert not db.scalar(select(outbox.c.id))


def test_review_waits_for_class_evidence(local):
    now = 1893499200
    with local.begin() as db:
        student, target, previous = seed(db, now)
        db.execute(
            update(schedule)
            .where(schedule.c.id == previous)
            .values(starts=now - 3 * 86400, ends=now - 3 * 86400 + 3600)
        )
        db.execute(
            update(schedule)
            .where(schedule.c.id == target)
            .values(starts=now - 5400, ends=now - 1800)
        )
        worker.discover(db, now)

    def unexpected(*args):
        pytest.fail(
            "the old question alone does not establish the current lesson's content"
        )

    assert worker.evaluate(lambda: now, unexpected)
    with local.begin() as db:
        assert db.scalar(select(jobs.c.state)) == "skipped"
        db.execute(
            recordings.insert().values(
                id=str(uuid4()),
                owner=student.id,
                lesson_id=target,
                size=10,
                received=10,
                sha256="0" * 64,
                status="ready",
                segments=[{"start_ms": 0, "end_ms": 1800, "text": "功的计算"}],
                evidence=[{"topic": "功", "segment": 0, "quote": "功的计算"}],
            )
        )

    def review(url, owner, job, data):
        source = data["sources"][0]
        assert source["lesson_id"] == target and source["kind"] == "teaching"
        return worker.Decision(
            action="notify",
            text="回听功的计算，写出公式的使用条件",
            source=0,
            reason="本节课讲授了功",
        )

    assert worker.evaluate(lambda: now + 901, review)
    with local.begin() as db:
        assert db.scalar(select(outbox.c.source_lesson)) == target
