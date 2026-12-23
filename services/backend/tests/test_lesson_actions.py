from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import os
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import select

from learning import lesson_routes, study
from learning.db import Binding, sessions
from learning.workspace_schema import activities
from test_lesson_marks import lesson, position, base  # noqa: F401
from test_lesson_routes import act, prepare, route, step


def bind(lesson, origin):
    with sessions.begin() as db:
        db.add(Binding(owner=lesson["owner"], qwenpaw="http://127.0.0.1:1/" + str(uuid4()),
                       deeptutor=origin, tool_digest=sha256(uuid4().bytes).hexdigest()))


def test_native_exam_holds_existing_links_and_does_not_consume_the_background_job(client, lesson, monkeypatch):
    import time
    from learning import class_worker
    from learning.classroom_schema import recordings
    from learning.exam_schema import exams
    path = prepare(client, lesson)
    plan = route(client, path)
    now = int(time.time())
    exam, rid = str(uuid4()), lesson["recording"]
    with sessions.begin() as db:
        db.execute(exams.insert().values(id=exam, owner=lesson["owner"], topic="独立作答",
                   minutes=10, source={"course_id": lesson["course"]}, paper=[], answers=[],
                   revision=1, started_at=now, ends_at=now + 600, state="active"))
        db.execute(recordings.update().where(recordings.c.id == rid).values(status="transcribed"))
    calls = []
    monkeypatch.setattr(class_worker, "analyze", lambda *args: calls.append(1) or [])
    assert not class_worker.work_once(rid)
    assert not calls
    assert client.post(path + "/route", json={}).status_code == 409
    link = step(plan, "slides")["links"][0]
    assert act(client, path, plan, "open", link_id=link["link_id"]).status_code == 409
    with sessions.begin() as db:
        db.execute(exams.update().where(exams.c.id == exam).values(ends_at=now - 1))
    assert class_worker.work_once(rid) and calls == [1]
    assert step(route(client, path), "slides")["links"][0] == link


def test_practice_receipt_reuses_activity_and_refuses_changed_goal(client, lesson, monkeypatch):
    path = prepare(client, lesson)
    plan = route(client, path)
    bind(lesson, "http://127.0.0.1:1/" + str(uuid4()))
    exercise = plan["practice"][0]
    requests = []

    def external(url, owner, skill, goal, schema, data):
        requests.append(data)
        assert "读图" in goal and "第3题" in data["excerpt"] and "第4题" not in data["excerpt"]
        return dict(question="读图时如何确定电抗正负号？", options=["确认所在半平面", "只看电阻", "忽略坐标"],
                    correct=0, explanation="电抗弧的位置决定符号。")

    monkeypatch.setattr(study, "run_model", external)
    args = lesson_routes.Action(kind="quiz", version=plan["version"], request_id=uuid4(),
        link_id=exercise["link_id"], action=exercise["action"])
    def submit():
        with sessions() as db:
            return lesson_routes.act(plan["mark"]["mark_id"], args, SimpleNamespace(id=lesson["owner"]), db)
    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = [task.result() for task in [pool.submit(submit), pool.submit(submit)]]
    assert a == b and len(requests) == 1
    key = a["activity_id"]
    result = client.get("/api/workspace/activities/" + key).raise_for_status().json()
    assert "correct" not in result["product"] and result["source"]["page"] == 2
    assert act(client, path, plan, "quiz", request_id=str(args.request_id),
               link_id=exercise["link_id"], action="derive").status_code == 409
    with sessions() as db:
        assert list(db.scalars(select(activities.c.id).where(activities.c.owner == lesson["owner"]))) == [key]


def test_image_only_page_is_a_real_render_and_assessment_stops_old_links(client, lesson):
    from learning.assessment_scope import assessments
    asset = lesson["files"]["supplement"]
    data = position(lesson, material_id=asset, file_revision=asset, page=152)
    row = client.put(base(lesson) + "/marks", json=data).raise_for_status().json()
    path = "/api/classroom/marks/" + row["mark_id"]
    plan = route(client, path)
    item = next(p for s in plan["steps"] for p in s["links"] if p["page"] == 152)
    assert item["scan"] and not item["excerpt"]
    url = path + "/image/" + item["link_id"]
    response = client.get(url, params={"version": plan["version"]}).raise_for_status()
    assert response.content.startswith(b"\x89PNG") and len(response.content) > 1024
    with sessions.begin() as db:
        db.execute(assessments.insert().values(id=str(uuid4()), owner=lesson["owner"],
                   course_id=lesson["course"], declaration="进行中，禁用提示"))
    assert client.get(url, params={"version": plan["version"]}).status_code == 409
    assert act(client, path, plan, "open", link_id=item["link_id"]).status_code == 409


@pytest.mark.skipif(not os.getenv("ALAN_TEST_READER"), reason="requires an isolated native DeepTutor reader")
def test_append_through_native_reader_preserves_notes_and_receipts(client, lesson):
    bind(lesson, os.environ["ALAN_TEST_READER"])
    path = prepare(client, lesson)
    plan = route(client, path)
    link = step(plan, "supplement")["links"][0]
    key = link["link_id"]
    blank = act(client, path, plan, "annotation", link_id=key).raise_for_status().json()
    first = act(client, path, plan, "annotate", link_id=key, content="原批注",
                annotation_version=blank["annotation_version"]).raise_for_status().json()
    params = dict(link_id=key, request_id=str(uuid4()), annotation_version=first["annotation_version"],
                  content="补记：留意电抗的符号")
    for _ in range(2):
        appended = act(client, path, plan, "annotate", **params).raise_for_status().json()
        assert appended["annotation"] == "原批注\n补记：留意电抗的符号"
    assert act(client, path, plan, "annotate", link_id=key, content="过期内容",
               annotation_version=first["annotation_version"]).status_code == 409
    existing = client.get("/api/workspace/materials/" + link["material_id"],
                          params={"page": link["page"]}).raise_for_status().json()
    assert existing["annotation"] == appended["annotation"]
