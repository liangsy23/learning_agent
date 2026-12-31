"""Replaying a failed question must not submit a second visible message."""
from uuid import uuid4

from sqlalchemy import select, update

from learning import agent_store
from learning.agent_schema import runs
from learning.chat_retry import failure_hint
from learning.db import sessions
from test_chat_v13 import client, reader  # noqa: F401


def fail_turn(client, cid, *, tool=False, question="现代通信技术的传送方式有哪些", **fields):
    key, lease = str(uuid4()), str(uuid4())
    client.post(cid + "/turns", json=dict(id=key, text=question, **fields)).raise_for_status()
    with sessions.begin() as db:
        assert db.execute(update(runs).where(runs.c.id == key, runs.c.state == "queued")
                          .values(state="running", lease=lease, lease_until=agent_store.now_ms()+60000)).rowcount == 1
        if tool:
            agent_store.add_event(db, key, "tool", {"name": "note"})
    agent_store.finish(key, lease, "failed", error=failure_hint("credit_balance_exhausted, provider detail"))
    return key


def test_retry_updates_same_message_once(client, reader):
    login, cid, _ = reader
    keys = [fail_turn(client, cid, reasoning_effort="auto") for _ in range(3)]
    def history():
        return client.get(cid).raise_for_status().json()["messages"]
    original, = history()
    assert original["data"]["can_retry"] and original["data"]["failure_reason"] == "模型服务额度不足，请稍后重试。"
    url = "/api/agent/runs/" + keys[-1] + "/retry"
    assert client.post(url.replace(keys[-1], keys[0])).status_code == 409
    login(1)
    assert client.post(url).status_code in (403, 404)
    login(0)
    attempt = client.post(url).raise_for_status().json()["id"]
    assert client.post(url).raise_for_status().json()["id"] == attempt
    pending, = history()
    assert pending["id"] == original["id"] and pending["run_id"] == attempt
    assert not pending["data"].get("can_restore")
    lease = str(uuid4())
    with sessions.begin() as db:
        assert len(db.scalars(select(runs.c.id).where(runs.c.id.in_(keys), runs.c.state == "failed")).all()) == 3
        assert db.execute(update(runs).where(runs.c.id == attempt, runs.c.state == "queued")
                          .values(state="running", lease=lease, lease_until=agent_store.now_ms()+60000)).rowcount == 1
    agent_store.finish(attempt, lease, "completed", answer="有线传输和无线传输。")
    question, reply = history()
    assert question["id"] == original["id"] and not question["data"].get("can_retry")
    assert reply["role"] == "assistant" and reply["text"].startswith("有线")
    assert client.post(url).raise_for_status().json()["id"] == attempt


def test_different_scope_and_tool_run_are_not_replayed(client, reader):
    _, cid, _ = reader
    fail_turn(client, cid, help_level="deep")
    key = fail_turn(client, cid, tool=True)
    messages = client.get(cid).raise_for_status().json()["messages"]
    assert len(messages) == 2 and all(not m["data"]["can_retry"] for m in messages)
    assert client.post("/api/agent/runs/" + key + "/retry").status_code == 409
    assert "超时" in failure_hint("timeout https://example.invalid/")
    assert not failure_hint("unknown backend details")
