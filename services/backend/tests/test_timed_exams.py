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
        score = exams.submit(task.id, user, db)["result"]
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
        question, card = exam_dialogue.prepare(db, context)
        assert card["state"] == "clarify" and card["choices"] and exams.Paper not in called
        monkeypatch.setattr(exam_dialogue, "previous", lambda db, run: card)
        text, result = exam_dialogue.prepare(db, {**context, "text": "电路基础，10 分钟，只要选择题"})
        assert result["state"] == "ready" and "欧姆" not in str(result) and "开始" in text
