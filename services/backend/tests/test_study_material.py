"""A selection has to keep the same request, source, page, and scope."""
from uuid import uuid4

from sqlalchemy import select

from learning import agent_store as store
from learning.classroom_schema import courses, terms
from learning.db import Asset, sessions
from test_practice_chat import API, start, student
from test_study_skills import GRAPH

QUESTION = "根据《第一章.pdf》第 2 页，给我画一张知识图谱。"


def add(client, course=None, name="第一章.pdf"):
    params = {"name": name}
    if course:
        params["course_id"] = course
    return client.post("/api/files", params=params, content=b"%PDF-test").raise_for_status().json()["id"]


def duplicates(client):
    test = add(client, name="其他资料.pdf")
    with sessions.begin() as db:
        owner = db.scalar(select(Asset.owner).where(Asset.id == test))
        term, first, second = (str(uuid4()) for _ in range(3))
        db.execute(terms.insert().values(id=term, owner=owner, name="2026 秋"))
        db.execute(courses.insert(), [dict(id=k, owner=owner, name=n, term_id=term)
                                     for k, n in ((first, "信息论"), (second, "高数"))])
    return {first: add(client, first), second: add(client, second)}


def issue(client, question=QUESTION):
    key, lease, path = start(client, question)
    run, _ = store.load_execution(key, lease)
    payload = run["payload"]
    assert not (payload.get("practice") or payload.get("study_skill") or payload.get("auto_file_ids"))
    store.finish(key, lease, "completed", payload["material_clarification"])
    message = client.get(path).json()["messages"][-1]
    assert "material_pending" not in message["data"]
    return key, path, message["data"]["study_materials"]


def choose(key, file):
    return {"auto_route": True, "study": {"material_run": key, "asset_id": file}}


def test_select_and_resume_once(client, student):
    files = duplicates(client)
    origin, path, choices = issue(client)
    assert {f["course_id"]: f["id"] for f in choices} == files
    assert all(f["term"] == "2026 秋" and f["page"] == 2 for f in choices)
    cid = path.rsplit("/", 1)[-1]
    selected = choices[1]
    config = choose(origin, selected["id"])
    def attempt(p, override=config):
        return client.post(p + "/turns", json={"id": str(uuid4()), "text": "用第二份", "config": override})
    assert attempt(path, choose(origin, add(client, name="同学.pdf"))).status_code == 409
    assert attempt(API + "conversations/" + client.post(API+"conversations", json={}).json()["id"]).status_code == 409
    student(1)
    assert attempt(path).status_code == 404
    student()
    key, lease, _ = start(client, "用第二份", cid, config=config)
    run, _ = store.load_execution(key, lease)
    payload = run["payload"]
    assert run["text"] == QUESTION and payload["study_skill"] == "graph"
    assert payload["source"]["asset_id"] == selected["id"] and payload["source"]["page"] == 2
    assert payload["source"]["course_id"] == selected["course_id"]
    assert "auto_file_ids" not in payload
    store.persist(key, lease, payload={**payload, "study_product": GRAPH, "source_info": payload["source"]})
    store.finish(key, lease, "completed")
    history = client.get(path).json()["messages"]
    assert history[-3]["data"]["study_resumed"] == key
    assert "study_materials" not in history[-3]["data"] and history[-2]["text"] == "用第二份"
    assert history[-1]["data"]["activities"][0]["source"]["asset_id"] == selected["id"]
    assert attempt(path).status_code == 409


def test_ordinal_never_moves_and_course_is_authoritative(client, student):
    duplicates(client)
    key, path, choices = issue(client, "根据《第一章.pdf》第 2 页，考我两道。")
    assert len(choices) == 2
    first, second = choices
    client.patch("/api/files/" + first["id"] + "/assignment", json={"course_id": None}).raise_for_status()
    pending = client.get(path).json()["messages"][-1]
    assert pending["data"]["study_materials"] == [second]
    assert "2. 第一章.pdf" in pending["text"] and first["course"] not in pending["text"]
    response = client.post(path + "/turns", json={"id": str(uuid4()), "text": "用第一份"})
    assert response.status_code == 409
    key, lease, _ = start(client, "用第二份", path.rsplit("/", 1)[-1], config={})
    run, _ = store.load_execution(key, lease)
    assert run["payload"]["practice"]["count"] == 2
    assert run["payload"]["source"]["asset_id"] == second["id"]


def test_missing_material_no_guess_and_one_attachment_can_resume(client, student):
    near = add(client, name="信道编码与容量.ppt")
    key, path, choices = issue(client, "根据《信道编码和容量.ppt》第 8 页，做几张记忆卡")
    assert [f["id"] for f in choices] == [near]
    client.delete("/api/files/" + near).raise_for_status()
    assert not client.get(path).json()["messages"][-1]["data"]["study_materials"]
    file = add(client, name="新名字.pdf")
    key, lease, _ = start(client, "用这份", path.rsplit("/", 1)[-1], attachment_ids=[file])
    run, _ = store.load_execution(key, lease)
    assert run["payload"]["study_skill"] == "flashcards"
    assert run["payload"]["source"]["asset_id"] == file and run["payload"]["source"]["page"] == 8


def test_unique_course_no_question_and_user_must_authorize(client, student):
    files = duplicates(client)
    key, lease, _ = start(client, "信息论的" + QUESTION)
    run, _ = store.load_execution(key, lease)
    assert run["payload"]["source"]["asset_id"] == next(iter(files.values()))
    assert run["payload"]["study_skill"] == "graph"
    key, lease, _ = start(client, "先不要根据《第一章.pdf》第 2 页画图谱，只讨论方法。")
    run, _ = store.load_execution(key, lease)
    assert "material_pending" not in run["payload"] and "study_skill" not in run["payload"]
