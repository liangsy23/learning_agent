from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from learning import exams
from learning.db import User, sessions
from learning.planning_tools import corrected_exam_priorities, requested_exam_result


def test_sealing_partial_score_retry_and_calibration(accounts, monkeypatch):
    now = 100000
    monkeypatch.setattr(exams, "time", SimpleNamespace(time=lambda: now))
    calls = []
    def model(db, owner, task, evidence, schema):
        calls.append(schema)
        if schema is exams.Paper:
            return exams.Paper(questions=[{"prompt": "求电压并说明依据。", "criteria": [
                {"description": "引用欧姆定律", "points": 1}, {"description": "得到6V", "points": 2}]}])
        if schema is exams.Marking:
            if calls.count(schema) == 1:
                raise HTTPException(502, "受控评分中断")
            return exams.Marking(items=[{"earned": [True, False], "feedback": "列式正确，量级有误。"}], next_step="练习量级估算。")
        return exams.Correction(explanation="老师新卷指出参考方向问题。", next_step="复核两种参考方向。")
    monkeypatch.setattr(exams, "model", model)
    with sessions() as db:
        user, other = [SimpleNamespace(id=db.scalar(select(User.id).where(User.name == n))) for n in accounts[0]]
        task = exams.Create(id=uuid4(), topic="欧姆定律", minutes=1)
        first = exams.create(task, user, db)
        lookup = {"owner":user.id,"created":now*1000,"text":"今晚刚交的模拟卷哪里失分？"}
        assert requested_exam_result(db,lookup) is None
        assert first["server_now"] == now and first["ends_at"] - first["server_now"] == 60
        assert not corrected_exam_priorities(db, user.id)
        assert first["questions"] == [{"prompt": "求电压并说明依据。", "points": 3}] and first["result"] is None
        assert exams.create(task, user, db) == first and calls.count(exams.Paper) == 1
        with pytest.raises(HTTPException) as denied:
            exams.get_exam(task.id, other, db)
        assert denied.value.status_code == 404
        draft = exams.Draft(answers=["U=IR；0.6V。"], revision=0)
        assert exams.save_draft(task.id, draft, user, db)["revision"] == 1
        assert exams.save_draft(task.id, draft, user, db)["revision"] == 1
        with pytest.raises(HTTPException) as stale:
            exams.save_draft(task.id, exams.Draft(answers=["替换"], revision=0), user, db)
        assert stale.value.status_code == 409
        now = first["ends_at"]
        assert exams.get_exam(task.id, user, db)["state"] == "expired"
        with pytest.raises(HTTPException) as late:
            exams.save_draft(task.id, exams.Draft(answers=["U=6V"], revision=1), user, db)
        assert late.value.status_code == 409
        with pytest.raises(HTTPException):
            exams.submit(task.id, user, db)
        assert exams.get_exam(task.id, user, db)["state"] == "submitted"
        row = exams.submit(task.id, user, db)
        assert row["timed_out"] is True
        assert row["result"]["total"] == 1 and row["result"]["max_points"] == 3
        assert exams.submit(task.id, user, db) == row and calls.count(exams.Marking) == 2
        lookup["created"] = now*1000
        recall = requested_exam_result(db,lookup)
        assert recall["score"] == 1 and recall["marked_answers"][0]["student_answer"] == draft.answers[0]
        assert "criteria" not in str(recall)
        assert requested_exam_result(db,{**lookup,"owner":other.id}) is None
        teacher = exams.ActualGrade(official_result="真实卷子的方向符号弄反了。")
        corrected = exams.calibrate(task.id, teacher, user, db)
        assert corrected["result"] == row["result"]
        assert exams.calibrate(task.id, teacher, user, db) == corrected and calls.count(exams.Correction) == 1
        assert corrected_exam_priorities(db, user.id) == [{"topic": task.topic,
            "next_step": "复核两种参考方向。", "explanation": "老师新卷指出参考方向问题。"}]
        assert not corrected_exam_priorities(db, other.id)


def test_early_blank_submit_does_not_ask_model_to_invent_awards(accounts, monkeypatch):
    monkeypatch.setattr(exams, "model", lambda *args: exams.Paper(questions=[{"prompt": "解释",
        "criteria": [{"description": "解释成立", "points": 2}]}]))
    with sessions() as db:
        user = SimpleNamespace(id=db.scalar(select(User.id).where(User.name == accounts[0][0])))
        task = exams.Create(id=uuid4(), topic="练习", minutes=30)
        exams.create(task, user, db)
        sealed = exams.submit(task.id, user, db)
        assert sealed["timed_out"] is False
        score = sealed["result"]
        assert score["total"] == 0 and score["items"][0]["feedback"] == "未作答。"


def test_exam_waits_for_start_and_reopens_without_reset(accounts, monkeypatch):
    clock = 10000
    monkeypatch.setattr(exams, "time", SimpleNamespace(time=lambda: clock))
    monkeypatch.setattr(exams, "model", lambda *args: exams.Paper(questions=[
        {"prompt": "未开考不应出现", "criteria": [{"description": "判分依据", "points": 4}]}]))
    with sessions() as db:
        user, other = [SimpleNamespace(id=db.scalar(select(User.id).where(User.name == n))) for n in accounts[0]]
        task = exams.Create(id=uuid4(), topic="综合概念", minutes=10, defer_start=True)
        pending = exams.create(task, user, db)
        assert pending["state"] == "ready" and pending["question_count"] == 1
        assert not pending["ends_at"] and "questions" not in pending
        clock += 24 * 3600
        assert exams.get_exam(task.id, user, db)["state"] == "ready"
        with pytest.raises(HTTPException):
            exams.submit(task.id, user, db)
        with pytest.raises(HTTPException):
            exams.start(task.id, other, db)
        started = exams.start(task.id, user, db)
        assert started["ends_at"] == clock + 600 and "判分依据" not in str(started)
        clock += 50
        assert exams.start(task.id, user, db)["ends_at"] == started["ends_at"]
        assert exams.page_scope("第3至30页") == list(range(3, 31))


def test_exam_dialogue_has_an_open_question_and_a_ready_state(accounts, monkeypatch):
    from learning import exam_dialogue
    called = []
    def answer(db, owner, task, evidence, schema):
        called.append(schema)
        if schema == exam_dialogue.Plan:
            return schema(requirements="电路基础，10分钟，选择题", minutes=10)
        return exams.Paper(questions=[{"prompt": "电阻单位", "criteria": [{"description": "欧姆", "points": 1}]}])
    monkeypatch.setattr(exams, "model", answer)
    with sessions() as db:
        owner = db.scalar(select(User.id).where(User.name == accounts[0][0]))
        context = dict(id=str(uuid4()), conversation_id=str(uuid4()), owner=owner, payload={}, text="电路这章，考考我")
        question, card, draft = exam_dialogue.prepare(db, context)
        assert draft is None and card["state"] == "clarify" and card["choices"] and exams.Paper not in called
        monkeypatch.setattr(exam_dialogue, "previous", lambda db, run: card)
        text, result, draft = exam_dialogue.prepare(db, {**context, "text": "电路基础，10 分钟，只要选择题"})
        assert result["state"] == "ready" and "欧姆" not in str(result) and "开始" in text
        user = SimpleNamespace(id=owner)
        assert not exams.recent(user, db)  # the worker hasn't committed a receipt yet
        assert exam_dialogue.publish(db, owner, result, draft)
        db.commit()
        monkeypatch.setattr(exam_dialogue, "previous", lambda db, run: result)
        revised = dict(context, id=str(uuid4()), text="改成五分钟，只出三道选择题")
        assert exam_dialogue.revising(revised["text"])
        assert not exam_dialogue.revising("把课表改成课前五分钟提醒")
        _, replacement, paper = exam_dialogue.prepare(db, revised)
        assert paper.replaces == result["id"] and exams.recent(user, db)[0]["id"] == result["id"]
        assert exam_dialogue.publish(db, owner, replacement, paper)
        db.commit()
        with pytest.raises(HTTPException) as old:
            exams.start(result["id"], user, db)
        assert old.value.status_code == 409
        assert [row["id"] for row in exams.recent(user, db)] == [replacement["id"]]
        assert not exams.get_exam(replacement["id"], user, db)["ends_at"]
        current = exams.start(replacement["id"], user, db)
        assert not exam_dialogue.publish(db, owner, result, exam_dialogue.Prepared(draft.questions, replacement["id"]))
        assert exams.get_exam(current["id"], user, db)["ends_at"] == current["ends_at"]


def test_simulation_with_separate_assisted_retry(accounts, monkeypatch):
    from learning import exam_dialogue

    def answer(db, owner, task, evidence, schema):
        if schema == exams.Question:
            assert evidence["当时作答"] == "TEM"
            return schema(prompt="反过来，两分量都为零是什么模式？", hint="注意横向分量",
                          correct_answer="TEM", criteria=[dict(description="TEM", points=1)])
        assert schema == exams.Marking
        return schema(items=[dict(earned=[evidence["student_answers"]==["TEM"] and
            evidence["mode"]=="practice"], feedback="比较两个纵向分量")], next_step="复核定义")
    monkeypatch.setattr(exams, "model", answer)
    with sessions() as db:
        user, other = [SimpleNamespace(id=db.scalar(select(User.id).where(User.name == n))) for n in accounts[0]]
        key, qid, attempt = uuid4(), uuid4(), exams.PracticeAttempt(id=uuid4())
        item = exams.Question(prompt="纵向电场为零而纵向磁场不为零是什么模式？",
                              hint="想想电场", correct_answer="TE", criteria=[dict(description="TE", points=1)])
        prepared = exam_dialogue.Prepared([{**item.model_dump(), "id": str(qid)}], None)
        assert exam_dialogue.publish(db, user.id, {"id":str(key), "source":None,
                                                   "requirements":"波导","minutes":5}, prepared)
        db.commit()
        opened = exams.start(key, user, db)
        assert opened["mode"]=="independent" and "correct_answer" not in str(opened)
        with pytest.raises(HTTPException) as denied:
            exams.help_question(key, qid, exams.Help(kind="hint"), user, db)
        assert denied.value.status_code == 409
        ref = {"paper":str(key), "question":str(qid)}
        with pytest.raises(HTTPException):
            exams.review_context(db, user.id, ref)
        with pytest.raises(HTTPException):
            exams.practice(key, qid, attempt, user, db)
        exams.save_draft(key, exams.Draft(answers=["TEM"], revision=0), user, db)
        sealed = exams.submit(key, user, db)
        assert not sealed["result"]["items"][0]["assisted"] and sealed["result"]["items"][0]["correct_answer"]=="TE"
        with pytest.raises(HTTPException) as forbidden:
            exams.practice(key, qid, attempt, other, db)
        assert forbidden.value.status_code == 404
        context = exams.review_context(db, user.id, ref)
        assert context["submitted"] == "TEM" and context["assessment"]["correct_answer"] == "TE"
        assert "overview" not in context
        with pytest.raises(HTTPException):
            exams.review_context(db, other.id, ref)
        with pytest.raises(HTTPException):
            exams.review_context(db, user.id, {**ref, "question": str(uuid4())})
        exercise = exams.practice(key, qid, attempt, user, db)
        assert exercise["state"] == exercise["mode"] == "practice" and not exercise["ends_at"]
        assert len(exercise["questions"]) == 1 and "correct_answer" not in str(exercise)
        assert exams.practice(key, qid, attempt, user, db)["questions"] == exercise["questions"]
        question = exercise["question_data"][0]
        exams.help_question(attempt.id, question["id"], exams.Help(kind="hint"), user, db)
        exams.save_draft(attempt.id, exams.Draft(answers=["TEM"], revision=0), user, db)
        result = exams.submit(attempt.id, user, db)["result"]
        assert result["items"][0]["assisted"] and result["total"]==1
        assert exams.get_exam(key, user, db)["result"]==sealed["result"] and sealed["result"]["total"]==0


def test_display_title_is_separate_from_the_full_brief():
    topic = "电磁场课程，按《10(7).pdf》“导行电磁波与波导”整章组卷，侧重模式概念，共三道选择题。"
    assert exams.short_title(None, topic) == "导行电磁波与波导自测"
    assert exams.short_title("波导模式", topic) == "波导模式"
    assert exams.short_title(topic, "波导模式") == "波导模式"


def test_choices_get_an_unprimed_key_before_publication(monkeypatch):
    base = exams.Question(prompt="选正数", options=["-1", "1"], correct_answer="A",
                          explanation="旧解释", criteria=[dict(description="旧依据", points=4)])
    def review(_db, _owner, _instruction, visible, schema):
        assert schema is exams.ChoiceReview
        assert tuple(visible["questions"][0]) == ("number", "prompt", "options", "multiple")
        assert visible["questions"][0]["number"] == 2
        return schema(items=[dict(number=2, options=["A. -1", "B. 1"], explanation="1 大于零", letters=["B"])])
    monkeypatch.setattr(exams, "model", review)
    first = base.model_copy(update={"options": []})
    result = exams.review_choices(None, None, [first, base])
    assert result[0] == first and base.correct_answer == "A"
    assert result[1].options == ["-1", "1"] and result[1].correct_answer == "B"
    assert result[1].explanation == "1 大于零" and result[1].criteria[0].points == 4
    assert result[1].criteria[0].description == "选出B"
    with pytest.raises(HTTPException):
        exams.review_choices(None, None, [first, base, base])


def test_followup_does_not_send_students_back_to_an_expired_timer(accounts, monkeypatch):
    from learning import continuations as feed
    with sessions() as db:
        owner = db.scalar(select(User.id).where(User.name == accounts[0][0]))
        monkeypatch.setattr(feed.time, "time", lambda: 100000)
        def event(state, end, minutes=5):
            db.execute(exams.exams.insert().values(id=str(uuid4()), owner=owner,
                topic="考纲和私有条件不进入跟进", minutes=minutes, delivery={"title": "力学"},
                source=None, paper=[{"correct_answer": "A"}], answers=[""], revision=0,
                started_at=end-300, ends_at=end, state=state))
        event("active",101000)
        event("active",100000)
        event("submitted",99000)
        event("active",10000)
        event("graded",95000)
        event("practice",0,0)
        cards = [card for card in feed.jobs(db,owner) if card["kind"]=="exam"]
        assert [card["state"] for card in cards] == ["active","expired","submitted","expired"]
        assert cards[-1]["archive"] == "filed" and "archive" not in cards[1]
        assert all(card["title"]=="力学" and "paper" not in card for card in cards)
        assert "考纲" not in str(cards) and "correct_answer" not in str(cards)
