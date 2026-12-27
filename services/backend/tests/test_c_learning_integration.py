"""Handwriting / study integration on the disposable PostgreSQL schema, without model calls."""
from contextlib import nullcontext
import json
import time
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from learning import (agent_api, agent_worker, attempt_evidence, study, study_corrections,
                      study_journal, study_progress, study_suggestions, workspace)
from learning.agent_schema import runs
from learning.classroom_schema import courses, lessons, recordings, terms
from learning.db import Asset, Binding, User, engine, uid
from learning.workspace_schema import activities


@pytest.fixture
def lesson(monkeypatch):
    if engine.url.host != "127.0.0.1" or engine.url.port != 55437:
        pytest.skip("Use the isolated local PostgreSQL instance")
    with engine.connect() as conn, Session(bind=conn, join_transaction_mode="create_savepoint",
                                            expire_on_commit=False) as db:
        tx = conn.begin()
        owner, term, course, key, audio, page = [uid() for _ in range(6)]
        user = SimpleNamespace(id=owner)
        db.add(User(id=owner, name=uid(), password_hash="no-login"))
        db.flush()
        db.execute(terms.insert().values(id=term, owner=owner, name="测试学期"))
        db.execute(courses.insert().values(id=course, owner=owner, term_id=term, name="测试课程"))
        db.add_all([Binding(owner=owner, qwenpaw="http://model.invalid/"+uid(),
                            deeptutor="http://documents.invalid/"+uid(), tool_digest=uid()),
                    Asset(id=page, owner=owner, name="lesson.pdf", size=100, course_id=course)])
        db.flush()
        db.execute(lessons.insert().values(id=key, owner=owner, course_id=course, starts=1, ends=2,
                                           cancelled=False, chapter="课堂", material_id=page))
        db.execute(recordings.insert().values(id=audio, owner=owner, lesson_id=key, size=0, received=0,
            sha256="0"*64, status="ready", segments=[dict(text="序言", start_ms=0, end_ms=1),
                dict(text="本次考推导", start_ms=1, end_ms=2)],
            evidence=[dict(topic="考试", segment=1, quote="本次考推导", chapter="第 3 页", material_id=page)]))
        db.commit()
        for kind, source, position, original, revision in [
            ("recording", audio, 0, "序言", "另一段校订"),
            ("recording", audio, 1, "本次考推导", "本次只考应用"),
            ("page", page, 3, "书中原话", "第三页校订"),
            ("page", page, 4, "书中原话", "第四页校订"),
        ]:
            body = study_journal.Correction(kind="课堂转写", original=original, revision=revision)
            study_journal.correct(kind, source, position, body, user, db)
        monkeypatch.setattr(workspace, "read_page", lambda *_: {"text": "书中原话"})
        monkeypatch.setattr(agent_worker, "sessions", sessionmaker(
            bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False))
        monkeypatch.setattr(study, "skill_content", lambda *_: "模拟技能")
        prompts = []

        def generate(url, owner, session, prompt, schema, *args, **kwargs):
            prompts.append(prompt)
            if schema == study.PracticeHint:
                return schema(text="观察哪个量在变化？")
            return schema(question="什么是导数？", options=["斜率", "长度", "面积"], correct=0, explanation="切线的斜率。")

        monkeypatch.setattr(study, "generate", generate)
        try:
            yield SimpleNamespace(db=db, user=user, audio=audio, page=page, course=course, prompts=prompts)
        finally:
            db.close()
            tx.rollback()


def chat(lesson, text="解释这个知识点", **source):
    db, user = lesson.db, lesson.user
    key = agent_api.ConversationInput()
    agent_api.new_conversation(key, user, db)
    body = agent_api.TurnInput(id=uuid4(), text=text, source=source, config={"auto_route": True})
    agent_api.send_turn(key.id, body, user, db)
    run = dict(db.execute(select(runs).where(runs.c.id == str(body.id))).mappings().one())
    origin = getattr(db.get(Binding, user.id), run["engine"])
    ref = {"engine": run["engine"], "origin": origin}
    run["payload"] = agent_worker.prepare_source(run, ref)
    return run


def test_selected_audio_in_team_and_local_chat_and_quizzes(lesson, monkeypatch):
    from pathlib import Path
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[3]))
    from dev import local_study
    monkeypatch.setattr(local_study, "sessions", lambda: nullcontext(lesson.db))
    monkeypatch.setattr(local_study.store, "persist", lambda *args, **kwargs: None)
    from learning import study_review
    reviews = []

    def checker(origin, owner, session, prompt, schema, *args, **kwargs):
        reviews.append(json.loads(prompt.splitlines()[-1]))
        return schema(unique=True, index=0, explanation="切线的斜率。")

    monkeypatch.setattr(study_review, "generate", checker)
    monkeypatch.setattr(local_study.local_model, "enabled", lambda url: url == local_study.local_model.URL)
    run = chat(lesson, recording_id=lesson.audio, segment=1)
    info = run["payload"]["source_info"]
    assert info["quote"] == "本次考推导"
    assert (info["asset_id"], info["page"]) == (lesson.page, 3)
    data = local_study.context(run)
    assert "本次只考应用" in data["personal_corrections"] and "校订" not in data["personal_corrections"]
    assert "本次只考应用" not in data["material"]
    team = agent_worker.prompt_for(run, {"synced_order": 0})
    local_prompts = []

    def local_chat(prompt, schema):
        local_prompts.append(prompt)
        return schema(answer="模拟回答", quotes=[])

    monkeypatch.setattr(local_study.local_model, "complete", local_chat)
    local_study.answer(run, "lease", lambda: False)
    run = chat(lesson, text="出一道选择题", recording_id=lesson.audio, segment=1)
    assert run["payload"]["practice"]["count"] == 1
    quiz = agent_worker.prompt_for(run, {"synced_order": 0})
    local_study.answer(run, "lease", lambda: False)
    for prompt in (team, local_prompts[-1], quiz, lesson.prompts[-1]):
        assert "本次只考应用" in prompt and "本次考推导" in prompt
        assert "另一段校订" not in prompt and "第三页校订" not in prompt
    assert "本次只考应用" not in json.dumps(run["payload"], ensure_ascii=False)
    assert reviews[0]["原文"] == "本次考推导" and "personal_corrections" not in reviews[0]


def test_only_explicit_owned_source_may_send_corrections(lesson, monkeypatch):
    for source in (dict(recording_id=lesson.audio), dict(asset_id=lesson.page)):
        implicit = chat(lesson, **source)
        assert "study_correction_source" not in implicit["payload"]
    run = chat(lesson, asset_id=lesson.page, page=3)
    prompt = agent_worker.prompt_for(run, {"synced_order": 0})
    assert "第三页校订" in prompt
    assert "第四页校订" not in prompt and "本次只考应用" not in prompt
    with pytest.raises(HTTPException) as error:
        study_corrections.for_turn(lesson.db, dict(run, owner=uid()))
    assert error.value.status_code == 404
    for change in (dict(material_scope="material"), dict(assessment_rule={"active": True}),
                   dict(source_info={"asset_id": lesson.page, "page": 4}),
                   dict(source={"asset_id": lesson.page, "page": 4},
                        source_info={"asset_id": lesson.page, "page": 4})):
        assert not study_corrections.for_turn(lesson.db, dict(run, payload=dict(run["payload"], **change)))
    monkeypatch.setattr(study_corrections, "restricted", lambda *_: True)
    assert not study_corrections.for_turn(lesson.db, run)


def quiz_task(lesson, **source):
    task = study.Task(id=uuid4(), kind="quiz", source=source)
    study.create(task, lesson.user, lesson.db)
    return task.id


def test_workspace_quiz_keeps_personal_revision_out_of_evidence(lesson):
    key = quiz_task(lesson, recording_id=lesson.audio, segment=1)
    sent = json.loads(lesson.prompts[-1].splitlines()[-1])
    assert sent["quote"] == "本次考推导"
    assert "本次只考应用" in sent["personal_corrections"] and "第三页校订" not in sent["personal_corrections"]
    assert "personal_corrections" not in study.owned(lesson.db, lesson.user.id, key).source
    quiz_task(lesson, asset_id=lesson.page, page=3)
    sent = json.loads(lesson.prompts[-1].splitlines()[-1])
    assert sent["excerpt"] == "书中原话"
    assert "第三页校订" in sent["personal_corrections"]


def test_clearing_reflection_cannot_erase_hint_from_progress_or_suggestions(lesson):
    db, user = lesson.db, lesson.user
    key = quiz_task(lesson, asset_id=lesson.page, page=3)
    study.request_hint(key, study.HelpRequest(level="只给提示", choice=1), user, db)
    body = study.Answer(choice=0, assistance="none", submission_id=uuid4())
    receipt = study.answer(key, body, user, db)["answer"]
    assert study.answer(key, body, user, db)["answer"] == receipt
    assert receipt["correct"] and receipt["help_count"] == 1 and receipt["assistance"] == "hint"
    study.reflection(key, study.Reflection(kind="clear", revision=1), user, db)
    for legacy in (False, True):
        if legacy:
            # Existing receipts from C had help_count, without the P4 fields.
            db.execute(activities.update().where(activities.c.id == str(key)).values(
                answer=dict(choice=0, correct=True, help_count=1)))
        now = int(time.time())
        row = next(attempt_evidence.quiz_rows(db, user.id, (now+1)*1000, str(key)))
        assert (row["assistance"], row["assistance_timing"]) == ("hint", "before")
        facts = study_progress.progress(db, user.id, now, {lesson.course: ("测试课程", "测试学期")})
        assert facts["latest"][0]["state"] == "assisted"
        actions = []
        study_suggestions.exercise_steps(facts, lambda action, *a, **kw: actions.append(action))
        assert actions == ["retry"]


def test_page_text_prefers_current_ocr_and_preserves_control_byte_fallback(lesson, monkeypatch):
    from learning.library_index import REVISION
    from learning.library_schema import documents, pages
    db = lesson.db
    material = dict(asset_id=lesson.page, pages=4, origin="http://documents.invalid", upstream=uid())
    db.execute(documents.insert().values(asset_id=lesson.page, revision=REVISION,
                                         state="ready", attempts=1, after=0))
    for page, ocr in [(1, True), (2, False)]:
        db.execute(pages.insert().values(asset_id=lesson.page, page=page, body=f"资料第{page}页",
                                         folded="", ocr=ocr))
    monkeypatch.setattr(workspace, "upstream", lambda *_: {"text": "无\x00效"})
    assert workspace.unit_text(material, 1) == "无 效"
    assert workspace.page_text(db, material, 1) == ("资料第1页", True)
    assert workspace.page_text(db, material, 2) == ("资料第2页", False)
    assert workspace.page_text(db, material, 3) == ("", False)
    db.execute(documents.update().where(documents.c.asset_id == lesson.page).values(revision=REVISION - 1))
    assert workspace.page_text(db, material, 1) == ("", False)


def test_chapter_number_does_not_create_an_unrelated_link(lesson):
    db = lesson.db
    db.execute(recordings.update().where(recordings.c.id == lesson.audio).values(
        evidence=[dict(segment=1, topic="考试", chapter="第 3 章", material_id=lesson.page)]))
    source = workspace.Source(recording_id=lesson.audio, segment=1)
    info = workspace.resolve(db, lesson.user.id, source)
    assert info["quote"] == "本次考推导" and "asset_id" not in info and "page" not in info
