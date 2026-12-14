"""HTTP, worker and real PostgreSQL coverage. No native/model services required."""
import asyncio
import json
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import select, update

from learning import agent_store as store, agent_worker, practice
from learning.agent_native import DeepTutor
from learning.agent_schema import messages, events, runs
from learning.auth import digest
from learning.db import Binding, User, sessions
from learning.workspace_schema import study_generations
from test_practice_protocol import PAIR, final, part

API = "/api/agent/"
ITEMS = "/api/workspace/activities"
REASON = "我犹豫过 B，还是选 A。\n每次都翻就没有信息？"


@pytest.fixture
def student(client, accounts):
    users, password = accounts
    with sessions.begin() as db:
        for name in users:
            owner = db.scalar(select(User.id).where(User.name == name))
            tag = uuid4().hex
            db.add(Binding(owner=owner, qwenpaw="http://qp-" + tag,
                           deeptutor="http://dt-" + tag, tool_digest=digest(tag)))

    def login(index=0):
        client.post("/api/login", json={"name": users[index], "password": password}).raise_for_status()

    login()
    return login


def start(client, text="围绕二元对称信道 p=1，考我一下。", conversation=None, **extra):
    cid = conversation or client.post(API + "conversations", json={}).json()["id"]
    key, lease = str(uuid4()), str(uuid4())
    body = {"id": key, "text": text, "config": {"auto_route": True}, **extra}
    path = API + "conversations/" + cid
    response = client.post(path + "/turns", json=body)
    response.raise_for_status()
    assert client.post(path + "/turns", json=body).json()["id"] == key
    with sessions.begin() as db:
        db.execute(update(runs).where(runs.c.id == key).values(lease=lease, state="running"))
    return key, lease, path


def test_reminder_receipt_follows_current_plan_and_owner(client, student):
    api = "/api/advice/"
    client.put(api + "settings", json={"quiet_from": 0, "quiet_to": 0}).raise_for_status()
    due = int(time.time()) + 3600
    goal = client.post(api + "goals", json={"title": "复习数学", "remind_at": due}).json()
    item = api + "goals/" + goal["id"]
    key, lease, path = start(client, "到点提醒我复习数学")
    store.persist(key, lease, "tool", {"name": "learning_set_reminder", "state": "success",
                                      "output": json.dumps({"reminder": goal})})
    store.finish(key, lease, "completed", "手机肯定会响")

    def latest():
        return client.get(path).json()["messages"][-1]

    assert "已保存提醒" in latest()["text"] and "肯定会响" not in latest()["text"]
    assert latest()["data"]["reminders"][0]["delivery"] == "waiting"
    registration = api + "reminders/registrations"
    report = {"goal_id": goal["id"], "edition": due, "notify_at": due}

    def send(state, **fields):
        return client.post(registration, json={"items": [{**report, "state": state, **fields}]})

    assert send("posted").status_code == 422
    assert send("exact", notify_at=due + 600).json()["accepted"] == []
    for state in ("blocked", "approximate", "exact"):
        assert send(state).json()["accepted"] == [goal["id"]]
        assert latest()["data"]["reminders"][0]["delivery"] == state
    assert client.post(api + "reminders/" + goal["id"] + "/ack", json={"edition": due}).status_code == 409
    for enabled, expected in ((False, "disabled"), (True, "waiting")):
        client.put(api + "settings", json={"android": enabled, "quiet_from": 0, "quiet_to": 0}).raise_for_status()
        assert latest()["data"]["reminders"][0]["delivery"] == expected
    assert send("exact").json()["accepted"] == [goal["id"]]
    client.patch(item, json={"remind_at": due + 60}).raise_for_status()
    assert send("exact").json()["accepted"] == []
    assert latest()["data"]["reminders"][0]["delivery"] == "waiting"
    assert latest()["data"]["reminders"][0]["remind_at"] == due + 60
    student(1)
    assert send("exact", edition=due + 60, notify_at=due + 60).json()["accepted"] == []
    assert client.get(path).status_code == 404
    other, token, other_path = start(client, "提醒我复习")
    store.persist(other, token, "tool", {"name": "learning_set_reminder", "state": "success",
                                        "output": json.dumps({"reminder": goal})})
    store.finish(other, token, "completed", "未设置")
    assert "reminders" not in client.get(other_path).json()["messages"][-1]["data"]
    student()
    client.delete(item).raise_for_status()
    assert latest()["data"]["reminders"] == [{"goal_id": goal["id"], "delivery": "removed"}]


def issue(client, cancel=False, partial=False):
    key, lease, path = start(client, "围绕二元对称信道 p=1，考我两道。" if partial else "围绕 p=1 考我一下。")
    run, ref = store.load_execution(key, lease)
    assert run["capability"] == "deep_question" and run["payload"]["config"]["question_types"] == ["choice"]
    store.persist(key, lease, dispatched=True)
    store.update_reference(key, lease, session_id="native-" + key)
    store.persist(key, lease, "answer", {"text": "PRIVATE_BAD"}, native_seq=2, answer="PRIVATE_BAD")
    store.persist(key, lease, "study_candidate", practice.candidate(part()), native_seq=3)
    if cancel:
        client.post(API + "runs/" + key + "/cancel", json={"id": str(uuid4())}).raise_for_status()
    if partial:
        result = final(PAIR, {**PAIR, "question_id": "q_2", "options": {}})
    else:
        result = final()
    store.persist(key, lease, "study_candidate", practice.candidate(result), native_seq=5)
    assert "PRIVATE" not in client.get(API + "runs/" + key + "/events").text
    store.finish(key, lease, "completed", "PRIVATE_NATIVE_REPLY")
    with pytest.raises(store.LeaseLost):
        store.finish(key, lease, "completed", "PRIVATE_DUPLICATE")
    for url in [path, API + "runs", API + "runs/" + key + "/events?after=0", ITEMS]:
        response = client.get(url)
        response.raise_for_status()
        assert all(piece not in response.text for piece in ["PRIVATE", "correct_answer", "explanation", "qa_pair"])
    with sessions() as db:
        assert db.scalar(select(study_generations.c.staged).where(study_generations.c.run_id == key)) is None
        for table in (messages, events):
            assert "PRIVATE" not in str(db.execute(select(table).where(table.c.run_id == key)).all())
    return key, path


def test_chat_reconnect_and_recall(client, student):
    key, path = issue(client)
    current = client.get(path).json()
    assert current["active_run"] is None
    [card] = current["messages"][-1]["data"]["activities"]
    url = ITEMS + "/" + card["id"]
    student(1)
    assert client.get(url).status_code == client.get(path).status_code == 404
    assert client.post(url + "/draft", json={"choice": 0, "revision": 0}).status_code == 404
    assert client.post(url + "/answer", json={"choice": 0}).status_code == 404
    student()
    draft = {"choice": 0, "reason": REASON, "revision": 0}
    for _ in range(2):
        assert client.post(url + "/draft", json=draft).json()["draft"]["revision"] == 1
    copy = client.get(path).json()["messages"][-1]["data"]["activities"][0]
    assert copy["draft"]["reason"] == REASON and "correct" not in copy["product"]
    assert client.post(url + "/draft", json={**draft, "choice": 1}).status_code == 409
    assert client.post(url + "/answer", json=draft).status_code == 409
    assert client.post(url + "/answer", json={"choice": 0, "version": 2}).status_code == 409
    attempt = {**draft, "revision": 1, "submission_id": str(uuid4())}
    with ThreadPoolExecutor(2) as pool:
        a, b = pool.map(lambda _: client.post(url + "/answer", json=attempt), range(2))
    assert a.status_code == b.status_code == 200
    submitted = client.get(url).json()
    assert submitted == a.json() == b.json() and "draft" not in submitted
    assert submitted["answer"]["choice"] == 0 and submitted["answer"]["reason"] == REASON
    assert submitted["answer"]["correct"] is False and submitted["product"]["correct"] == 1
    for change in ({"choice": 1}, {"reason": "new"}, {"submission_id": str(uuid4())}):
        assert client.post(url + "/answer", json={**attempt, **change}).status_code == 409
    assert client.post(url + "/draft", json=draft).status_code == 409
    assert client.get(path).json()["messages"][-1]["data"]["activities"] == [submitted]
    for text, explain in [("我刚选啥", False), ("我刚才为什么错", True), ("我刚才哪错了？不要讲答案。", False)]:
        k, token, new = start(client, text)
        asyncio.run(agent_worker.execute(k, token))
        answer = client.get(new).json()["messages"][-1]["text"]
        review = client.get(new).json()["messages"][-1]["data"]
        assert review["study_prompt"] == {"question": PAIR["question"], "options": list(PAIR["options"].values())}
        assert "PRIVATE_SOLUTION" not in str(review)
        assert ("PRIVATE_SOLUTION" in answer) == explain
        assert "犹豫过 B" in answer and "选了 A" in answer
    student(1)
    k, token, new = start(client, "我刚才选了什么？")
    asyncio.run(agent_worker.execute(k, token))
    assert "还没有" in client.get(new).json()["messages"][-1]["text"]


def test_cancel_wins_and_skip_is_not_incorrect(client, student):
    key, path = issue(client, cancel=True)
    assert client.get(API + "runs/" + key).json()["state"] == "cancelled"
    assert client.get(ITEMS).json() == []
    key, path = issue(client, partial=True)
    message = client.get(path).json()["messages"][-1]
    [quiz] = message["data"]["activities"]
    assert message["data"]["study_issue"]["missing"] == 1
    url = ITEMS + "/" + quiz["id"]
    skipped = client.post(url + "/draft", json={"revision": 0, "skipped": True}).json()
    assert skipped["draft"]["skipped"] and skipped["answer"] is None
    k, token, _ = start(client, "只补剩下的题", path.rsplit("/", 1)[-1])
    run, _ = store.load_execution(k, token)
    assert run["payload"]["practice"]["count"] == 1 and run["payload"]["practice"]["exclude"] == [PAIR["question"]]
    k, token, other = start(client, f"提交 {quiz['id'][:8]} A {REASON}")
    asyncio.run(agent_worker.execute(k, token))
    assert client.get(url).json()["answer"]["reason"] == REASON
    assert "PRIVATE_SOLUTION" in client.get(other).json()["messages"][-1]["text"]


def test_native_wire_replay_is_filtered_at_source(monkeypatch):
    class Stream:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def close(self):
            pass

        async def send(self, text):
            assert "session_id" not in json.loads(text)

        async def __aiter__(self):
            for e in [{"type": "content", "content": "PRIVATE_PREFACE"}, part(),
                      {"type": "tool_result", "metadata": {"output": "PRIVATE_TOOL"}},
                      final(), {"type": "done", "metadata": {"status": "completed"}}]:
                yield json.dumps({"session_id": "s", "turn_id": "t", **e})

    async def check():
        adapter = DeepTutor({"origin": "http://example.test", "session_id": "shared"})
        try:
            run = {"id": "r", "capability": "deep_question", "payload": {"practice": {"count": 1}}}
            sequence = [e async for e in adapter.stream(run, "test", False)]
            assert [e["kind"] for e in sequence] == ["admitted", "study_candidate", "study_candidate", "terminal"]
            assert "PRIVATE" not in str([e for e in sequence if e["kind"] != "study_candidate"])
        finally:
            await adapter.close()

    monkeypatch.setattr("learning.agent_native.connect", lambda *a, **k: Stream())
    asyncio.run(check())
