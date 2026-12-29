from uuid import uuid4

import pytest
from sqlalchemy import update

from learning.classroom_schema import recordings
from learning.db import sessions
from productivity_fixture import transcript
from test_lesson_marks import base, lesson, position  # noqa: F401


def configure(client, lesson, roles=("primary", "slides", "supplement", "homework"), revision=0):
    items = [dict(role=role, material_id=lesson["files"][role], file_revision=lesson["files"][role])
             for role in roles]
    return client.put(base(lesson) + "/reading", json=dict(revision=revision, sources=items))


def prepare(client, lesson, *, audio=True, page=13):
    edit = configure(client, lesson).raise_for_status().json()
    assert edit["revision"] == 1
    extra = dict(recording_id=lesson["recording"], offset_ms=59500) if audio else {}
    row = client.put(base(lesson) + "/marks", json=position(lesson, page=page, **extra)).raise_for_status().json()
    return "/api/classroom/marks/" + row["mark_id"]


def route(client, path):
    return client.post(path + "/route", json={}).raise_for_status().json()


def act(client, path, plan, kind, **params):
    return client.post(path + "/action", json={**dict(
        request_id=str(uuid4()), version=plan["version"], kind=kind), **params})


def step(plan, role):
    return next(s for s in plan["steps"] if s["role"] == role)


@pytest.mark.parametrize("asked,printed", [("二十三", "23"), ("10", "十"), ("０９", "9")])
def test_spoken_problem_number_locates_a_page_without_topic_words(asked, printed):
    from learning.reading_path import homework
    text = "第1题 分析折射率。\n第" + printed + "题 用上面的数据求解。\n第2题 计算电压。"
    work = {"pages": {73: text}}
    found = homework(work, ["折射率"], "对应作业第" + asked + "题。")
    assert found and found[1:3] == (printed, 73)
    assert "分析折射率" not in found[3] and "计算电压" not in found[3]
    assert homework(work, ["折射率"], "对应作业第三十七题。") is None


def test_spoken_number_retrieved_independently_of_chapter_and_early_pages(client, lesson):
    from productivity_fixture import pdf
    raw = pdf(80, {**{p: "习题。电阻圆图。" for p in range(1, 23)}, 73: "第 23 题 用上面的数据求解。"})
    upload = client.post("/api/files", params={"name": "习题与数据.pdf", "course_id": lesson["course"]}, content=raw)
    key = upload.raise_for_status().json()["id"]
    lesson["files"]["homework"] = key
    from productivity_fixture import index_asset
    index_asset(lesson["owner"], key)
    path = prepare(client, lesson)
    changes = transcript()
    changes[59]["text"] += "对应作业第二十三题。"
    revise(lesson, changes)
    # A specific spoken assignment overrides an earlier page's generic example.
    result = route(client, path)
    assert step(result, "homework")["links"][0]["page"] == 73


def revise(lesson, data):
    with sessions.begin() as db:
        db.execute(update(recordings).where(recordings.c.id == lesson["recording"],
                   recordings.c.owner == lesson["owner"]).values(segments=data))


def test_real_worker_extends_one_quote_to_selected_books_and_revalidates_each_click(
    client, lesson, accounts, monkeypatch
):
    from learning import class_worker

    configure(client, lesson).raise_for_status()
    rid = lesson["recording"]
    files = lesson["files"]
    with sessions.begin() as db:
        db.execute(update(recordings).where(recordings.c.id == rid).values(status="transcribed"))

    def model(_, payload):
        if payload["start_segment"]:
            return {"items": []}
        return {"items": [
            {"segment": 59, "topic": "读图", "quote": "从图上读出归一化阻抗",
             "page": 13, "page_quote": "归一化阻抗"}
        ]}

    def entries():
        return next(r for r in client.get("/api/classroom/recordings").json() if r["id"] == rid)["evidence"]

    monkeypatch.setattr(class_worker, "analyze_batch", model)
    assert class_worker.work_once(rid)
    rows = entries()
    assert len({r["link_id"] for r in rows}) == 3
    tap = position(lesson, recording_id=rid, offset_ms=59500)
    saved = client.put(base(lesson) + "/marks", json=tap).raise_for_status().json()
    path = "/api/classroom/marks/" + saved["mark_id"]
    plan = route(client, path)
    assert {r["link_id"] for r in rows} == {l["link_id"] for l in plan["mark"]["audio"]["links"]}
    assert next(l for l in plan["mark"]["audio"]["links"] if l["page"] == 155)["printed_page"] == 143
    expected = {(files["slides"], 13), (files["supplement"], 155), (files["homework"], 2)}
    assert {(r["material_id"], r["page"]) for r in rows} == expected
    assert {r["quote"] for r in rows} == {"从图上读出归一化阻抗"}
    for r in rows:
        ref = "/api/classroom/recordings/" + rid + "/links/" + r["link_id"]
        response = client.get(ref).raise_for_status().json()
        assert (response["asset_id"], response["page"]) == (r["material_id"], r["page"])
        clicked = act(client, path, plan, "open", link_id=r["link_id"]).raise_for_status().json()
        assert (clicked["material_id"], clicked["page"]) == (r["material_id"], r["page"])
        if r["page"] == 155:
            selected = ref
            stale = r["link_id"]
    configure(client, lesson, ("primary", "slides", "homework"), revision=1).raise_for_status()
    assert client.get(selected).status_code == 404
    assert act(client, path, plan, "open", link_id=stale).status_code == 409
    assert {r["page"] for r in entries()} == {13, 2}
    # Recompute after selection, even if ASR/model are offline.
    configure(client, lesson, revision=2).raise_for_status()
    assert {r["page"] for r in entries()} == {13, 155, 2}
    assert client.get(selected).status_code == 404
    assert client.get(ref.replace(rid, str(uuid4()))).status_code == 404
    fresh = "/api/classroom/recordings/" + rid + "/links/" + entries()[0]["link_id"]
    client.post("/api/login", json=dict(name=accounts[0][1], password=accounts[1])).raise_for_status()
    assert client.get(fresh).status_code == 404


def test_full_order_and_only_changed_requirement_extends_the_example(client, lesson):
    path = prepare(client, lesson)
    plan = route(client, path)
    assert not plan["gaps"]
    assert [s["role"] for s in plan["steps"]] == ["primary", "slides", "supplement", "homework", "resume"]
    assert [[p["page"] for p in s["links"]] for s in plan["steps"]] == [
        [86, 87, 88], [12, 13, 14], [155, 156, 157], [2], [89]]
    assert plan["mark"]["audio"]["segment"] == 59
    book = step(plan, "supplement")
    assert [p["printed_page"] for p in book["links"]] == [143, 144, 145]
    assert "例题结束" in book["links"][-1]["excerpt"] and "推导" not in book["links"][-1]["excerpt"]
    assert "推导" in book["stop"] and "第3题" in step(plan, "homework")["stop"]
    assert all(p["printed_page"] is None for p in step(plan, "slides")["links"])
    assert [p["action"] for p in plan["practice"]] == ["read"]
    assert route(client, path) == plan
    link = book["links"][0]["link_id"]
    assert act(client, path, plan, "open", link_id=link).json()["page"] == 155
    data = transcript()
    data[59]["text"] = data[59]["text"].replace("推导不要求", "推导也要求")
    revise(lesson, data)
    after = route(client, path)
    assert after["version"] != plan["version"]
    assert act(client, path, plan, "open", link_id=link).status_code == 409
    assert [p["page"] for p in step(after, "supplement")["links"]] == [155, 156, 157, 158]
    assert [p["action"] for p in after["practice"]] == ["read", "derive"]
    for role in ("primary", "slides", "resume"):
        assert [p["page"] for p in step(after, role)["links"]] == [p["page"] for p in step(plan, role)["links"]]


def test_uncertain_speaker_manual_choice_recompute_and_stale_links(client, lesson, accounts):
    path = prepare(client, lesson)
    data = transcript()
    data[59].pop("speaker")
    revise(lesson, data)
    first = route(client, path)
    claim = next(r for r in first["requirements"] if r["action"] == "derive" and r["status"] == "unconfirmed")
    result = act(client, path, first, "confirm", claim_id=claim["claim_id"]).raise_for_status().json()
    assert result["confirmed"]
    queue = client.get("/api/workspace/continuations").raise_for_status().json()
    updates = [e for e in queue if e["kind"] == "change" and e["source"].get("recording_id") == claim["recording_id"]]
    assert len(updates)==1
    update = updates[0]
    assert claim["quote"] in update["reason"] and update["source"]["segment"]==claim["segment"]
    assert update["source"]["start_ms"]==claim["start_ms"]
    second = route(client, path)
    assert any(r["status"] == "confirmed" and r["action"] == "derive" for r in second["requirements"])
    assert configure(client, lesson, ("primary",)).status_code == 409
    request = configure(client, lesson, ("slides", "primary", "notice", "supplement"), 1)
    assert request.raise_for_status().json()["revision"] == 2
    new = route(client, path)
    assert any(r["source"] == "notice" and r["status"] == "historic" for r in new["requirements"])
    assert any(r["source"] == "notice" and r["status"] == "active" for r in new["requirements"])
    assert any("作业" in gap for gap in new["gaps"])
    ref = step(new, "supplement")["links"][0]["link_id"]
    client.patch("/api/files/" + lesson["files"]["supplement"] + "/assignment",
                 json=dict(course_id=lesson["other"])).raise_for_status()
    assert act(client, path, new, "open", link_id=ref).status_code == 409
    assert not any(s["role"] == "supplement" for s in route(client, path)["steps"])
    client.post("/api/login", json=dict(name=accounts[0][1], password=accounts[1])).raise_for_status()
    assert client.post(path + "/route", json={}).status_code == 404
    assert act(client, path, new, "open", link_id=ref).status_code == 404


def test_no_audio_no_oral_claims_and_late_page(client, lesson):
    path = prepare(client, lesson, audio=False, page=41)
    plan = route(client, path)
    assert not plan["requirements"] and plan["mark"]["audio"] is None
    assert any(p["page"] == 41 for p in step(plan, "slides")["links"])
    assert plan["gaps"]
    assert act(client, path, plan, "open", link_id=str(uuid4())).status_code == 404


def test_other_discipline_different_pages_and_an_incomplete_example():
    from learning.reading_path import plan_reading
    def doc(role, pages):
        return dict(role=role, material_id=str(uuid4()), name="课程资料", pages=pages)
    docs = [doc("slides", {4: "光路", 5: "折射率（又称光折射指数）", 6: "全反射"}),
            doc("primary", {22: "光路", 23: "全反射"}),
            doc("supplement", {9: "光折射指数 例题2，条件及图示。见下页。", 10: "续例2。步骤一。例题结束。"}),
            doc("homework", {22: "第7题 计算光折射指数。"})]
    result = plan_reading("折射率", {"material_id": docs[0]["material_id"], "page": 5}, docs,
                          [dict(action="calculate", status="active", required=True, topic="折射率")])
    assert [p["page"] for p in step(result, "supplement")["links"]] == [9, 10]
    assert "第7题" in step(result, "homework")["stop"]
    assert step(result, "resume")["links"][0]["page"] == 23
    del docs[2]["pages"][10]
    retry = plan_reading("折射率", {"material_id": docs[0]["material_id"], "page": 5}, docs, [])
    assert any("不完整" in gap for gap in retry["gaps"])


@pytest.mark.parametrize("line", [
    "往年只考波速。今年期末只考读图。不考近似推导。",
    "本次只考读图。不考近似推导。往年只考波速。",
])
def test_mixed_announcement_never_feeds_the_old_exam_to_an_open_goal(line, monkeypatch):
    from types import SimpleNamespace
    from learning import study_retrieval as search
    row = SimpleNamespace(ocr=False, body=line, name="考试说明.txt", id="a", page=1, state="ready")
    monkeypatch.setattr(search, "_rows", lambda *args: [row])
    hit, terms = search._scope(None, None, None, None)
    span = hit["pages"][0]
    assert span["excerpt"] == line[span["start"]-1:span["start"]-1+len(span["excerpt"])]
    assert "往年" not in span["excerpt"] and "不考近似推导" in span["excerpt"]
    assert "读图" in terms and "波速" not in terms
