from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from learning import advice_api, planning_tools
from learning.agent_api import ConversationInput, TurnInput, new_conversation, send_turn
from learning.advice_policy import Settings, quiet_until
from learning.auth import digest
from learning.db import Binding, User, sessions


@pytest.fixture
def students(accounts):
    with sessions.begin() as db:
        output = []
        for name in accounts[0]:
            person = db.scalar(select(User).where(User.name == name))
            ticket = str(uuid4())
            db.add(Binding(owner=person.id, deeptutor="http://dt-" + person.id,
                           qwenpaw="http://qp-" + person.id, tool_digest=digest(ticket)))
            output.append((SimpleNamespace(id=person.id), SimpleNamespace(headers={"authorization": "Bearer " + ticket})))
        return output


def test_reschedule_checks_owner_prior_time_and_same_goal(students):
    (user, gate), (_, other) = students
    with sessions() as db:
        goal = advice_api.create_goal(advice_api.NewGoal(title="实验", due_label="周五交"), user, db)
        assert goal["steps"] == []
        new = datetime(2034, 4, 5, 4, tzinfo=timezone.utc)
        move = planning_tools.Reschedule(goal_id=goal["id"], expected_time=0, when=new)
        assert len(planning_tools.read_plan(gate, db)["goals"]) == 1
        for _ in range(2):
            assert planning_tools.reschedule(move, gate, db)["reminder"]["id"] == goal["id"]
        assert planning_tools.read_plan(gate, db)["goals"][0]["due_label"] == "周五交"
        with pytest.raises(HTTPException) as stale:
            planning_tools.reschedule(move.model_copy(update={"when": new.replace(day=6)}), gate, db)
        assert stale.value.status_code == 409
        with pytest.raises(HTTPException) as missing:
            planning_tools.reschedule(move, other, db)
        assert missing.value.status_code == 404 and not planning_tools.read_plan(other, db)["goals"]


def test_three_day_rest_suppresses_due_reminders_and_preserves_tasks(students, monkeypatch):
    (user, gate), (_, other) = students
    now = int(datetime(2034, 4, 5, 4, tzinfo=timezone.utc).timestamp())
    clock = SimpleNamespace(time=lambda: now)
    monkeypatch.setattr(advice_api, "time", clock)
    monkeypatch.setattr(planning_tools, "time", clock)
    with sessions() as db:
        due = advice_api.create_goal(advice_api.NewGoal(title="休息期间", remind_at=now + 60), user, db)
        later = advice_api.create_goal(advice_api.NewGoal(title="恢复后", remind_at=now + 3 * 86400 + 70), user, db)
        pause = planning_tools.rest(planning_tools.Rest(days=3), gate, db)
        assert pause["rest_until"] == now + 3 * 86400
        assert planning_tools.read_plan(other, db)["rest_until"] == 0
        clock.time = lambda: now + 90
        assert planning_tools.rest(planning_tools.Rest(days=3), gate, db) == pause
        prefs = advice_api.configure(Settings(daily_limit=1), user, db)
        assert quiet_until(prefs, now + 90) == pause["rest_until"]
        assert not advice_api.pending_reminders(user, db)
        clock.time = lambda: now + 3 * 86400 + 90
        assert [r["id"] for r in advice_api.pending_reminders(user, db)] == [later["id"]]
        assert {r["id"] for r in advice_api.list_goals(user, db)} == {due["id"], later["id"]}


def test_direct_chat_rest_is_durable_with_send_and_replay(students):
    (user, gate), _ = students
    with sessions() as db:
        cid = new_conversation(ConversationInput(title="晚间收尾"), user, db)["id"]
        ask = TurnInput(id=uuid4(), text="我今天想休息，接下来三天不用学习提醒。请帮我设置。")
        first = send_turn(cid, ask, user, db)
        until = planning_tools.read_plan(gate, db)["rest_until"]
        assert until > 0
        assert send_turn(cid, ask, user, db)["id"] == first["id"]
        assert planning_tools.read_plan(gate, db)["rest_until"] == until


def test_only_clear_reminder_instructions_trigger_immediate_rest():
    for text in ["解释“三天不用提醒”是什么意思", "如果三天不用提醒，怎么操作？", "给我安排三天的学习提醒",
                 "三天不要提醒我？", "三天别提醒我。算了，别改。", "我想休息一下。", "暂停提醒三天，除了实验"]:
        assert planning_tools.stated_rest_days(text) is None
    assert planning_tools.stated_rest_days("今天休息，三天不用提醒。") == 3
    assert planning_tools.stated_rest_days("请帮我暂停学习提醒两周") == 14
    assert planning_tools.stated_rest_days("接下来一天我想休息，请停学习提醒，也别加任务。") == 1
    assert planning_tools.stated_rest_days("如果接下来一天我想休息，请停学习提醒，可以吗？") is None
