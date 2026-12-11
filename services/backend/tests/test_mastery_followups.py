"""The simulated clock applies only to these test records in an isolated schema."""
from datetime import datetime
from types import SimpleNamespace
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from learning import followup_api
from learning.advice_api import _stored_settings_map, delete_goal
from learning.agent_api import TurnInput, send_turn
from learning.agent_schema import conversations, messages, runs
from learning.agent_store import add_event, append_message, create_conversation, enqueue, finish
from learning.classroom_schema import courses, terms
from learning.db import Binding, User, sessions
from learning.followup_evidence import record_grade
from learning.followup_schema import attempts, recommendations


def uid():
    return str(uuid4())


@pytest.fixture
def fixture(accounts, monkeypatch):
    names, _ = accounts
    with sessions.begin() as db:
        students = [SimpleNamespace(id=db.scalar(select(User.id).where(User.name == n))) for n in names]
        owner = students[0].id
        db.add(Binding(owner=owner, deeptutor="http://dt-" + owner, qwenpaw="http://qp-" + owner, tool_digest=uid()))
        term, course, cid = uid(), uid(), uid()
        db.execute(terms.insert().values(id=term, owner=owner, name="模拟学期"))
        db.execute(courses.insert().values(id=course, owner=owner, name="模电", term_id=term))
        create_conversation(db, owner, cid, "原始课堂")
    grade_at = int(datetime(2026, 12, 7, 23, 50, tzinfo=ZoneInfo("Asia/Shanghai")).timestamp())
    clock = SimpleNamespace(time=lambda: grade_at)
    monkeypatch.setattr(followup_api, "time", clock)
    return SimpleNamespace(student=students[0], other=students[1], course=course, cid=cid, clock=clock, stamp=grade_at)


def card(db, f, cid, source):
    question_id = uid()
    run, _ = enqueue(db, f.student.id, cid, uid(), "请出一道题", "deeptutor", "mastery_path", {"source": source})
    question = dict(question_id=question_id, prompt="计算给定电路的时间常数。", objective={"id": "units", "name": "时间常数换算"})
    append_message(db, cid, uid(), "assistant", "请作答", {"products": [{"mastery_question": question}]}, run.id)
    db.execute(runs.update().where(runs.c.id == run.id).values(state="completed"))
    return question_id


def grade(db, f, cid, question_id, correct, *, stamp=None, final=True, result="", independent=True):
    response = {"question_id": question_id, "text": "我的数值与理由"}
    run, _ = enqueue(db, f.student.id, cid, uid(), response["text"], "deeptutor", "mastery_path", {"mastery_answer": response})
    product = {"mastery_grade": {"question_id": question_id, "is_correct": correct, "final": final,
                                  "result": result, "independent": independent, "feedback": "请检查单位换算。"}}
    record_grade(db, run, [product], f.stamp if stamp is None else stamp)
    record_grade(db, run, [product], f.stamp if stamp is None else stamp)
    db.execute(runs.update().where(runs.c.id == run.id).values(state="completed"))
    return run.id


def mistake(db, f):
    question = card(db, f, f.cid, {"course_id": f.course})
    grade(db, f, f.cid, question, False)
    assert followup_api.list_items(f.student, db) == []
    # Ten minutes later is local midnight, not 24 hours after the mistake.
    f.clock.time = lambda: f.stamp + 600
    rows = followup_api.list_items(f.student, db)
    assert len(rows) == 1 and rows[0]["available_at"] == f.clock.time()
    return rows[0]["id"]


def test_only_owned_final_grades_change_evidence(fixture):
    f = fixture
    with sessions.begin() as db:
        for correct, final, source in [(True, True, {"course_id": f.course}), (None, True, {"course_id": f.course}),
                                       (False, False, {"course_id": f.course}), (False, True, None)]:
            q = card(db, f, f.cid, source)
            grade(db, f, f.cid, q, correct, final=final)
        assert db.scalar(select(func.count()).select_from(attempts).where(attempts.c.owner == f.student.id)) == 1
        q = card(db, f, f.cid, {"course_id": f.course})
        aid = grade(db, f, f.cid, q, None, result="partial")
        receipt = db.execute(select(attempts).where(attempts.c.run_id == aid)).mappings().one()
        assert receipt.correct is None and receipt.independent is True
        assert not db.scalar(select(recommendations.c.id).where(recommendations.c.owner == f.student.id))


def test_ignore_stays_quiet_and_owned(fixture):
    f = fixture
    with sessions() as db:
        key = mistake(db, f)
        before = db.scalar(select(func.count()).select_from(messages).where(messages.c.conversation_id == f.cid))
        assert followup_api.list_items(f.other, db) == []
        with pytest.raises(HTTPException) as error:
            followup_api.start(key, f.other, db)
        assert error.value.status_code == 404
        for _ in range(2):
            assert followup_api.ignore(key, f.student, db)["state"] == "ignored"
        assert followup_api.list_items(f.student, db) == []
        assert _stored_settings_map(db, f.student.id).get("goals", []) == []
        assert before == db.scalar(select(func.count()).select_from(messages).where(messages.c.conversation_id == f.cid))


def test_appointment_is_one_editable_goal_and_cancel_sticks(fixture):
    import time
    f = fixture
    with sessions() as db:
        key = mistake(db, f)
        when = followup_api.Appointment(remind_at=int(time.time()) + 3600)
        result = followup_api.schedule(key, when, f.student, db)
        assert result["recommendation_id"] == key
        assert followup_api.schedule(key, when, f.student, db)["id"] == result["id"]
        assert len(_stored_settings_map(db, f.student.id)["goals"]) == 1
        assert followup_api.list_items(f.student, db) == []
        delete_goal(result["id"], f.student, db)
        with pytest.raises(HTTPException):
            followup_api.start(key, f.student, db)
        assert followup_api.list_items(f.student, db) == []


@pytest.mark.parametrize("legacy", [False, True])
def test_removed_course_cancels_its_review_without_changing_personal_work(fixture, legacy, monkeypatch):
    from importlib import import_module
    import time
    from learning.advice_api import NewGoal, _write_settings_map, store_goal
    from learning.classroom import delete_course
    f = fixture
    with sessions() as db:
        key = mistake(db, f)
        when = int(time.time()) + 3600
        manual = store_goal(db, f.student.id, NewGoal(title="约同学复习", course="模电", remind_at=when))
        review = followup_api.schedule(key, followup_api.Appointment(remind_at=when), f.student, db)
        cid = followup_api.start(key, f.student, db)["conversation_id"]
        prefs = _stored_settings_map(db, f.student.id)
        past = {**review, "id": uid(), "completed": True, "android_ack": when}
        _write_settings_map(db, f.student.id, {**prefs, "goals": [*prefs["goals"], past]})
        if legacy:
            db.execute(courses.delete().where(courses.c.id == f.course))
            migration = import_module("migrations.versions.0022_removed_course_reviews")
            monkeypatch.setattr(migration.op, "get_bind", db.connection)
            migration.upgrade()
        else:
            delete_course(f.course, f.student, db)
        goals = _stored_settings_map(db, f.student.id)["goals"]
        assert review["id"] not in [g["id"] for g in goals]
        assert manual in goals
        history = next(g for g in goals if g["id"] == past["id"])
        assert history["completed"] and history["remind_at"] is None and "recommendation_id" not in history
        assert db.scalar(select(conversations.c.archived).where(conversations.c.id == cid))
        assert not db.scalar(select(conversations.c.archived).where(conversations.c.id == f.cid))
        with pytest.raises(HTTPException) as gone:
            followup_api.start(key, f.student, db)
        assert gone.value.status_code == 404


def test_private_practice_retries_and_recalls_course_after_device_switch(fixture):
    f = fixture
    with sessions() as db:
        key = mistake(db, f)
        first = followup_api.start(key, f.student, db)
        assert followup_api.start(key, f.student, db) == first
        cid = first["conversation_id"]
        assert cid != f.cid
        db.execute(runs.update().where(runs.c.id == first["run_id"]).values(state="failed"))
        retry = followup_api.start(key, f.student, db)
        assert retry["conversation_id"] == cid and retry["run_id"] != first["run_id"]
        qid = uid()
        question = {"question_id": qid, "prompt": "换一组参数，再做一道。", "objective": {"name": "时间常数换算"}}
        append_message(db, cid, uid(), "assistant", "请作答", {"products": [{"mastery_question": question}]}, retry["run_id"])
        db.execute(runs.update().where(runs.c.id == retry["run_id"]).values(state="completed"))
        db.commit()
        assert followup_api.start(key, f.student, db) == retry
        answer = send_turn(cid, TurnInput(id=uid(), text="独立作答", engine="deeptutor", capability="mastery_path",
            mastery_answer={"question_id": qid, "text": "独立作答"}), f.student, db)
        run = db.execute(select(runs).where(runs.c.id == answer["id"])).mappings().one()
        assert run.payload["source"]["course_id"] == f.course
        db.execute(runs.update().where(runs.c.id == run.id).values(state="completed"))
        record_grade(db, run, [{"mastery_grade": dict(question_id=qid, is_correct=True, independent=True, final=True)}], f.clock.time())
        assert followup_api.list_items(f.student, db) == []
        history = followup_api.list_items(f.student, db, history=True)
        assert history[0]["conversation_id"] == cid
        assert history[0]["available_at"] == f.clock.time() + 3 * 86400


def test_final_partial_review_can_retry_with_new_card_and_assisted_success_is_not_mastery(fixture):
    f = fixture
    with sessions() as db:
        key = mistake(db, f)
        started = followup_api.start(key, f.student, db)
        first = started["conversation_id"]
        db.execute(runs.update().where(runs.c.id == started["run_id"]).values(state="completed"))
        qid = card(db, f, first, {"course_id": f.course})
        grade(db, f, first, qid, None, result="ungraded", final=False, stamp=f.clock.time())
        assert followup_api.list_items(f.student, db)[0]["state"] == "practicing"
        grade(db, f, first, qid, None, result="partial", stamp=f.clock.time())
        assert followup_api.list_items(f.student, db, history=True)[0]["conversation_id"] == first
        assert followup_api.list_items(f.student, db)[0]["state"] == "available"
        again = followup_api.start(key, f.student, db)
        assert again["conversation_id"] != first and followup_api.start(key, f.student, db) == again
        db.execute(runs.update().where(runs.c.id == again["run_id"]).values(state="completed"))
        qid = card(db, f, again["conversation_id"], {"course_id": f.course})
        grade(db, f, again["conversation_id"], qid, True, independent=False, stamp=f.clock.time())
        history = followup_api.list_items(f.student, db, history=True)
        assert {item["conversation_id"] for item in history} == {first, again["conversation_id"]}
        assert all(item["available_at"] == f.clock.time() + 86400 for item in history)


def test_review_reads_only_owned_visible_course_work_before_the_question(fixture):
    from learning.followup_evidence import course_review
    f = fixture
    with sessions.begin() as db:
        late = uid()
        create_conversation(db, f.student.id, late, "晚些时候的变式")
        for cid, correct, stamp in [(f.cid, False, f.stamp), (late, True, f.stamp + 86400)]:
            qid = card(db, f, cid, {"course_id": f.course})
            grade(db, f, cid, qid, correct, stamp=stamp)
        run = dict(capability="chat", owner=f.student.id, text="上次哪一步错了？", created=f.stamp * 1000,
                   payload={"source":{"course_id":f.course}})
        assert [item["correct"] for item in course_review(db, run)["attempts"]] == [False]
        run["created"] += 86400 * 1000
        assert [item["correct"] for item in course_review(db, run)["attempts"]] == [False, True]
        assert len(course_review(db, {**run, "text": "周三你说没有作答，请重新核对当时的批改。"})["attempts"]) == 2
        assert course_review(db, {**run, "owner": f.other.id}) is None
        assert course_review(db, {**run, "text": "解释一阶系统"}) is None
        db.execute(conversations.update().where(conversations.c.id == f.cid).values(archived=True))
        assert [item["correct"] for item in course_review(db, run)["attempts"]] == [True]


def test_interrupted_feedback_preserves_confirmed_native_grade(fixture):
    f = fixture
    lease = uid()
    with sessions.begin() as db:
        q = card(db, f, f.cid, {"course_id": f.course})
        run, _ = enqueue(db, f.student.id, f.cid, uid(), "独立作答", "deeptutor", "mastery_path",
                         {"mastery_answer": {"question_id": q, "text": "独立作答"}})
        add_event(db, run.id, "tool", {"metadata": {"tool_metadata": {"mastery_grade":
            {"result": {"question_id": q, "is_correct": False, "final": True, "independent": True}}}}})
        db.execute(runs.update().where(runs.c.id == run.id).values(lease=lease, state="running"))
    finish(run.id, lease, "interrupted", error="反馈中断")
    with sessions() as db:
        assert db.scalar(select(recommendations.c.evidence_id).where(recommendations.c.owner == f.student.id)) == run.id


def test_longitudinal_evidence_uses_distinct_independent_visible_work(fixture):
    from learning.followup_evidence import course_review
    f=fixture
    query=dict(owner=f.student.id, capability="chat", created=(f.stamp+100)*1000, payload={},
               text="上学期学过的东西，能用我自己做对过的题来类比吗？")
    with sessions() as db:
        q = card(db,f,f.cid,{"course_id":f.course})
        grade(db,f,f.cid,q,True,stamp=f.stamp)
        assert course_review(db,query)["demonstrated"] == []
        q = card(db,f,f.cid,{"course_id":f.course})
        second = grade(db,f,f.cid,q,True,stamp=f.stamp+1)
        assert course_review(db,query)["demonstrated"] == []  # same question phrasing
        db.execute(attempts.update().where(attempts.c.run_id==second).values(prompt="用另一组参数求时间常数。"))
        assert len(course_review(db,query)["demonstrated"][0]["examples"]) == 2
        assert not course_review(db,{**query,"owner":f.other.id})["demonstrated"]
        paraphrase = {**query, "text": "拿本人做过的一题说明驱动力、流量和储存量怎么对应。"}
        assert course_review(db, paraphrase) == course_review(db, query)
        assert course_review(db, {**paraphrase, "owner": f.other.id})["demonstrated"] == []
        last=card(db,f,f.cid,{"course_id":f.course})
        grade(db,f,f.cid,last,False,stamp=f.stamp+2)
        assert course_review(db,query)["demonstrated"] == []
        db.execute(conversations.update().where(conversations.c.id==f.cid).values(archived=True))
        history = {**query,"text":"我上次那道“时间常数”题怎么作答的？"}
        assert course_review(db,history) == {"mode":"no_match", "courses":[]}


def test_longitudinal_rephrasing_the_same_values_is_not_a_new_exercise():
    from learning.followup_evidence import exercise_signature

    initial = "电阻 R1 = 4.7 kΩ，电容 C1 = 100 nF。将 100 nF 换为 µF 后计算。"
    retest = r"现有 $C_1=100\ \mathrm{nF}$ 和 $R_1=4.70\ \text{k\Omega}$，求时间常数。"
    variant = "电路中的电阻 R = 2.2 kΩ，电容 C = 470 nF。请问时间常数是多少？"
    assert exercise_signature(initial) == exercise_signature(retest)
    assert exercise_signature(initial) != exercise_signature(variant)
