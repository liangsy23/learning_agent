"""The server stops the private invocation, never the student's main chat."""
import asyncio
from threading import Event
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from learning import agent_store, agent_worker, study_calls, study_execution
from learning.agent_native import QwenPaw
from learning.agent_schema import runs
from learning.db import sessions
from learning.workspace_schema import activities
from test_continuity import case  # noqa: F401
from test_practice_chat import student, start  # noqa: F401
from test_study_guide import room, begin, choose, LESSON  # noqa: F401


@pytest.mark.parametrize("timeout", [False, True])
def test_private_stop_is_scoped_to_an_active_call(monkeypatch, timeout):
    entered, left = Event(), Event()
    stopped = []
    sid = "alan-internal-study-check-" + str(uuid4())

    async def cancel(adapter, command):
        stopped.append(adapter.ref)
        return True
    monkeypatch.setattr(QwenPaw, "cancel", cancel)

    def waiting():
        with study_calls.session("http://private", "study-check-owner", sid) as stop:
            entered.set()
            assert stop.wait(2)
            left.set()
        with pytest.raises(study_calls.Interrupted):
            with study_calls.session("http://private", "owner", "study-next"):
                raise AssertionError("a stopped job started a new call")

    async def run():
        with pytest.raises(study_calls.Interrupted):
            await study_calls.run(waiting, cancelled=lambda: entered.is_set() and not timeout,
                                  timeout=.25 if timeout else 1, interval=.02)
        with study_calls.session("http://private", "owner", sid) as mark:
            assert mark is None
    asyncio.run(run())
    assert left.is_set()
    assert stopped == [dict(origin="http://private", agent_id="default", session_id=sid, user_id="study-check-owner")]


@pytest.mark.parametrize("cancel", [True, False])
def test_user_cancel_or_timeout_does_not_move_the_checkpoint(room, client, monkeypatch, cancel):
    root, call, done, path = begin(client, room)
    assert choose(call, "layers") == "chosen"
    done(LESSON)
    key, lease, _ = start(client, "来道例题", path.rsplit("/", 1)[-1],
        config=dict(auto_route=True, study=dict(guide_action="worked", guide_run=root["id"])))
    real = study_calls.run
    entered = Event()
    finished = Event()

    def delayed(*args):
        with study_calls.session("http://private", room["owner"], "study-" + key) as stop:
            entered.set()
            stop.wait(3)
            finished.set()
            return {"guide_product": LESSON}

    async def short_call(function, *args, **fields):
        return await real(function, *args, timeout=2 if cancel else .25, interval=.03, **fields)

    async def stop(adapter, command):
        assert adapter.ref["session_id"] == "study-" + key
        return True

    monkeypatch.setattr(study_calls, "run", short_call)
    monkeypatch.setattr(study_execution, "prepare_product", delayed)
    monkeypatch.setattr(QwenPaw, "cancel", stop)

    async def test():
        task = asyncio.create_task(agent_worker.execute(key, lease))
        assert await asyncio.to_thread(entered.wait, 2)
        if cancel:
            response = client.post("/api/agent/runs/" + key + "/cancel", json={"id":str(uuid4())})
            assert response.status_code == 202
        await task
    asyncio.run(test())
    assert finished.is_set()
    with sessions() as db:
        assert db.scalar(select(runs.c.state).where(runs.c.id == key)) == ("cancelled" if cancel else "completed")
        assert db.scalar(select(func.count()).select_from(activities).where(activities.c.origin_run == key)) == 0
    msgs = client.get(path).json()["messages"]
    assert next(m["data"]["study_guide"]["status"] for m in msgs if m["data"].get("study_guide")) == "active"
    if not cancel:
        assert msgs[-1]["data"]["guide_retry"] == key and "进度还在" in msgs[-1]["text"]
        retry, _, close, _ = begin(client, room, "只重试这一步", path, "retry", key, dispatched=False)
        assert retry["payload"]["guide_step"]["skill"] == "worked"
        assert retry["payload"]["guide_step"]["source"]["asset_id"] == room["source"]
        close(state="cancelled")
