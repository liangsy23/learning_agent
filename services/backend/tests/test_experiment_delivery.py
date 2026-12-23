"""Real owner scope, transaction boundaries and asynchronous candidate publication."""

import time
from uuid import uuid4

import pytest
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from learning import agent_store as store, study, experiment_worker as worker
from learning.advice_schema import preferences
from learning.agent_schema import conversations, messages, runs
from learning.assessment_scope import assessments
from learning.db import Asset, Binding, sessions
from learning.experiment_schema import opportunities as offers
from learning.workspace_schema import activities
from test_attempt_evidence import student, history_client  # noqa:F401

ASK = "这道题已经做完，我想自己验证串联电抗是不是就能匹配。"
ECHO = "我想探索用脉冲时差判断同轴线的断点位置。"
ROOT = "/api/agent/opportunities"


def uid():
    return str(uuid4())


def settings(s, **values):
    with sessions.begin() as db:
        data = {"quiet_from": 0, "quiet_to": 0, **values}
        db.execute(
            insert(preferences)
            .values(owner=s["owner"], settings=data)
            .on_conflict_do_update(index_elements=[preferences.c.owner], set_={"settings": data})
        )


@pytest.fixture
def actor(student, monkeypatch):
    s = student
    monkeypatch.delenv("LEARNING_EXPERIMENT_MODEL", raising=False)
    with sessions.begin() as db:
        origin = "http://127.0.0.1:1/" + uid()
        db.add(Binding(owner=s["owner"], qwenpaw=origin, deeptutor=origin, tool_digest=uid()))
    settings(s)
    return s


def run(s, text=ASK, state="completed", conversation=None, **payload):
    cid, key, lease = conversation or uid(), uid(), uid()
    with sessions.begin() as db:
        store.create_conversation(db, s["owner"], cid, "探索")
        source = dict(course_id=s["current"], asset_id=s["files"]["target"], page=1)
        store.enqueue(db, s["owner"], cid, key, text, "qwenpaw", "chat", {"source": source, **payload})
        db.execute(update(runs).where(runs.c.id == key).values(lease=lease, state="running", dispatched=True))
    store.finish(key, lease, state, "题目已经核对。")
    return cid, key


def lookup(s, key):
    with sessions() as db:
        return (
            db.execute(select(offers).where(offers.c.owner == s["owner"], offers.c.run_id == key))
            .mappings()
            .one_or_none()
        )


def feed(s, cid):
    with sessions() as db:
        return store.conversation_view(db, s["owner"], cid)["messages"][-1]


def issue(s, text=ASK):
    cid, key = run(s, text)
    pending = lookup(s, key)
    assert pending and pending.state == "pending"
    assert worker.run_once(pending.id)
    assert not worker.run_once(pending.id)
    current = lookup(s, key)
    assert current.state == "offered"
    card = feed(s, cid)["data"]["opportunity"]
    assert current.id == card["opportunity_id"] and card["message_id"] == feed(s, cid)["id"]
    assert card["version"] == 1 and card["why"] and card["basis"]
    assert not set(card) & {"parameters", "basis_formula", "challenge", "evaluation"}
    return current


def test_completion_is_not_success(actor, history_client, monkeypatch):
    s = actor
    for text in (
        "请带我学习阻抗匹配。",
        "我赶时间，作业已完成。",
        "只要答案，我想做个实验。",
        "做完之后再做实验。",
    ):
        cid, key = run(s, text)
        assert not lookup(s, key) and not feed(s, cid)["data"].get("opportunity")
    for extra in (
        dict(state="failed"),
        dict(assessment_rule={"declaration": "禁止辅助"}),
        dict(teaching_stage="probe"),
    ):
        _, key = run(s, **extra)
        assert not lookup(s, key)

    def forbidden(*args, **kwargs):
        pytest.fail("The main answer and study-now must not make experiment model requests")

    monkeypatch.setattr("learning.experiment_choice.prepare", forbidden)
    cid, key = run(s)
    message = feed(s, cid)
    assert message["text"] == "题目已经核对。" and message["data"]["opportunity"]["state"] == "pending"
    assert lookup(s, key).state == "pending"
    history_client.get("/api/agent/study-now").raise_for_status()


def test_async_scope_change_and_new_consent(actor, monkeypatch):
    s = actor
    cid, key = run(s)
    original = worker.choice.prepare

    def revoke(*args):
        with sessions.begin() as db:
            db.execute(update(Asset).where(Asset.id == s["files"]["target"]).values(course_id=s["other"]))
        return original(*args)

    monkeypatch.setattr(worker.choice, "prepare", revoke)
    assert worker.run_once(lookup(s, key).id)
    assert lookup(s, key).state == "skipped"
    assert not feed(s, cid)["data"].get("opportunity")


def quiz(s, count=2, partial=False):
    cid, key = run(s, "出一道阻抗圆图练习题。")
    ids = [uid() for _ in range(count)]
    with sessions.begin() as db:
        data = dict(activity_ids=ids, study_skill="quiz")
        if partial:
            data["study_issue"] = {"missing": 1}
        db.execute(
            update(messages).where(messages.c.run_id == key, messages.c.role == "assistant").values(data=data)
        )
        for i, k in enumerate(ids):
            db.execute(
                activities.insert().values(
                    id=k,
                    owner=s["owner"],
                    origin_run=key,
                    kind="quiz",
                    source=dict(course_id=s["current"], asset_id=s["files"]["target"], page=1),
                    created=store.now_ms(),
                    product={
                        "version": 1,
                        "question": f"从阻抗圆图读归一化阻抗，交点{0.3 + i}和+0.4。",
                        "options": ["甲", "乙", "丙", "丁"],
                        "correct": 0,
                        "explanation": "交点读数。",
                    },
                )
            )
    return key, ids


def submit(s, k, correct=True):
    with sessions.begin() as db:
        row = study.owned(db, s["owner"], k, True)
        study.submit(db, row, study.Answer(choice=0 if correct else 1, assistance="none"))


def test_answer_queue_only_after_all_successful_and_committed(actor):
    s = actor
    for partial, correct in [(True, True), (False, False), (False, True)]:
        key, ids = quiz(s, partial=partial)
        assert not lookup(s, key)
        submit(s, ids[0])
        assert not lookup(s, key)
        with sessions() as db:
            row = study.owned(db, s["owner"], ids[1], True)
            study.submit(db, row, study.Answer(choice=0, assistance="none"))
            db.rollback()
        assert not lookup(s, key)
        submit(s, ids[1], correct)
        item = lookup(s, key)
        if partial or not correct:
            assert not item
            continue
        assert item and item.state == "pending"
        submit(s, ids[1])
        assert lookup(s, key).id == item.id
        assert worker.run_once(item.id)
        assert lookup(s, key).state == "offered"
        assert lookup(s, key).template == "impedance"


def test_quiet_limits_invalid_preflight_and_user_rejection(actor, history_client, monkeypatch):
    s = actor
    settings(s, rest_until=int(time.time()) + 600)

    def check_no_card():
        cid, key = run(s)
        if item := lookup(s, key):
            worker.run_once(item.id)
        assert not feed(s, cid)["data"].get("opportunity")

    check_no_card()
    settings(s, review=False)
    check_no_card()
    settings(s, daily_limit=1)
    with monkeypatch.context() as m:
        m.setattr(worker.choice.catalog, "preflight", lambda *a: False)
        check_no_card()
    first = issue(s)
    command = {"kind": "dismiss", "request_id": uid(), "revision": 0}
    history_client.post(ROOT + "/" + first.id, json=command).raise_for_status()
    assert not feed(s, first.conversation_id)["data"].get("opportunity")
    assert history_client.get(ROOT + "/" + first.id).status_code == 404
    settings(s, daily_limit=10)
    dbstamp = store.now_ms() - 7200000
    with sessions.begin() as db:
        db.execute(update(offers).where(offers.c.id == first.id).values(offered_at=dbstamp))
    check_no_card()


@pytest.mark.parametrize("change", ["expire", "archive", "scope", "assessment", "withdraw", "binding"])
def test_open_and_replay_reauthorize(actor, history_client, change):
    s, client = actor, history_client
    item = issue(s)
    assert client.get(ROOT + "/" + item.id).status_code == 200
    with sessions.begin() as db:
        if change == "expire":
            db.execute(update(offers).where(offers.c.id == item.id).values(expires=store.now_ms() - 1))
        if change == "archive":
            db.execute(
                update(conversations).where(conversations.c.id == item.conversation_id).values(archived=True)
            )
        if change == "scope":
            db.execute(update(Asset).where(Asset.id == s["files"]["target"]).values(course_id=s["other"]))
        if change == "binding":
            db.execute(
                update(Binding)
                .where(Binding.owner == s["owner"])
                .values(qwenpaw="http://127.0.0.1:1/" + uid())
            )
        if change == "assessment":
            db.execute(assessments.insert().values(id=uid(), owner=s["owner"], declaration="独立作答"))
        if change == "withdraw":
            for k in s["activities"]:
                client.patch(
                    "/api/assistant/evidence/quiz:" + k, json={"revision": 0, "kind": "withdraw"}
                ).raise_for_status()
    assert client.get(ROOT + "/" + item.id).status_code in (404, 409)
    assert client.post(
        ROOT + "/" + item.id, json={"kind": "start", "request_id": uid(), "revision": 0}
    ).status_code in (404, 409)
    assert "opportunity" not in feed(s, item.conversation_id)["data"]


def test_no_interruption_during_unfinished_work_or_new_turn(actor):
    s = actor
    key, ids = quiz(s)
    with sessions() as db:
        cid = db.scalar(select(runs.c.conversation_id).where(runs.c.id == key))
    submit(s, ids[0])
    _, ask = run(s, conversation=cid)
    worker.run_once(lookup(s, ask).id)
    assert lookup(s, ask).state == "skipped"
    cid, ask = run(s)
    run(s, "先停一下，我现在要交作业。", conversation=cid)
    worker.run_once(lookup(s, ask).id)
    assert lookup(s, ask).state == "skipped"


def test_shared_rate_limit_and_expired_worker_lease(actor):
    from learning.advice_policy import delivery_time, settings as policy

    s = actor
    settings(s, daily_limit=1)
    cid, key = run(s)
    pending = lookup(s, key)
    with sessions.begin() as db:
        db.execute(
            update(offers)
            .where(offers.c.id == pending.id)
            .values(state="running", lease=uid(), lease_until=store.now_ms() - 1)
        )
    assert worker.run_once(pending.id)
    assert feed(s, cid)["data"]["opportunity"]["state"] == "offered"
    with sessions() as db:
        now = int(time.time())
        assert delivery_time(db, s["owner"], policy(db, s["owner"]), now) > now
    _, ask = run(s, ECHO)
    assert worker.run_once(lookup(s, ask).id)
    assert lookup(s, ask).state == "skipped"
