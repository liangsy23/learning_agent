"""Cross-term evidence, independent of the bounded study-now view."""
import time
from uuid import uuid4

import pytest
from sqlalchemy import select, update

from learning import study
from learning.db import Asset, sessions
from learning.workspace_schema import activities
from productivity_fixture import build_course, seed_student
from test_mastery_followups import card, fixture, grade  # noqa: F401


@pytest.fixture
def student(client, accounts, monkeypatch):
    monkeypatch.setenv("LEARNING_SHARED_MEMORY", "true")
    return seed_student(client, accounts[0][0], accounts[1], "independent", build_course())


def test_variants_track_goals_conditions_and_representation():
    from learning.learning_skills import describe
    a = describe("电阻 R=4.7 kΩ，电容 C=100 nF。求时间常数。")
    b = describe(r"C=100\ \mathrm{nF}, R=4.70\ \mathrm{k\Omega}，计算时间常数。")
    c = describe("电阻为4.7 kΩ，电容为100 nF，求截止频率。")
    d = describe("电阻为3.2 kΩ，电容为100 nF，求时间常数。")
    assert a["variant"] == b["variant"] != c["variant"]
    assert a["family"] == d["family"] and a["variant"] != d["variant"]
    assert a["target"] != c["target"]
    chart = describe("Smith chart 上归一化电阻圆 0.6 与电抗弧 -0.5 相交，求归一化阻抗")
    assert chart["skill_id"] == describe("从史密斯图上读标准化阻抗")["skill_id"] == "impedance.read"
    assert chart["family"] != describe("推导史密斯圆图的等电阻圆")["family"]
    assert chart["family"] != describe("从阻抗圆图读归一化导纳")["family"]
    assert chart["family"] != describe("阻抗值除以参考电阻，算出归一化阻抗")["family"]
    assert describe("单程时差乘以波速求距离")["family"] != describe("由回波往返时差求距离")["family"]
    assert describe("由50欧姆同轴线的反射波测距")["skill_id"] == "echo.distance"
    assert describe("由 R=8 Ω、U=2 V 求电流。")["target"] != describe("同电阻 8 Ω、电压 2 V 求功率。")["target"]


def test_old_answers_not_drowned_out_and_revocation(student):
    from learning.attempt_evidence import evidence_for
    owner = student["owner"]
    with sessions.begin() as db:
        data = db.execute(select(activities).where(activities.c.id == student["activities"][0])).mappings().one()
        now = int(time.time() * 1000)
        db.execute(activities.insert(), [dict(id=str(uuid4()), owner=owner, kind="quiz",
            created=now-30000, source=data.source, product={**data.product, "question":f"标尺 {n} 格求长度"},
            answer=data.answer, answered_at=now-20000) for n in range(178)])
        items = evidence_for(db, owner, skill_id="impedance.read")
        assert len(items) == 2
        assert {it["source"]["asset_id"] for it in items} == {student["files"][i] for i in ("slides","supplement")}
        assert len({it["variant"] for it in items}) == 2
        assert all(it["state"] == "independent" and it["correct"] for it in items)
        assert all(it["reason"] and it["answer"] and it["answered_at_ms"] > 10**12 for it in items)
        assert not evidence_for(db, str(uuid4()))
        db.execute(update(Asset).where(Asset.id == student["files"]["slides"]).values(course_id=student["other"]))
        assert len(evidence_for(db, owner, skill_id="impedance.read")) == 1


def test_missing_assistance_and_corrections_never_modify_student_words(student):
    from learning.attempt_evidence import evidence_for
    owner = student["owner"]
    with sessions.begin() as db:
        original = study.owned(db, owner, student["activities"][0])
        key = str(uuid4())
        db.execute(activities.insert().values(id=key, owner=owner, created=int(time.time()*1000),
            kind="quiz", product=original.product, source=original.source))
        response = study.Answer(choice=0, reason="这是我的原始推理", submission_id=uuid4())
        for _ in range(2):
            study.submit(db, study.owned(db, owner, key, True), response)
        items = evidence_for(db, owner)
        assert len(items) == 3 and items[0]["state"] == "unknown"
        assert items[0]["reason"] == response.reason
        for revision, flag in enumerate(("guess", "hint", "disputed", "clear")):
            study.reflect(db, study.owned(db, owner, key, True), study.Reflection(kind=flag, revision=revision))
            item = evidence_for(db, owner)[0]
            assert item["state"] == {"guess":"guess", "hint":"assisted", "disputed":"disputed",
                                     "clear":"unknown"}[flag]
            assert item["reason"] == response.reason


def test_native_grade_in_seconds_is_not_a_quiz_in_milliseconds(fixture, monkeypatch):
    from learning.attempt_evidence import evidence_for
    from learning.agent_schema import conversations
    f = fixture
    monkeypatch.setenv("LEARNING_SHARED_MEMORY", "true")
    with sessions.begin() as db:
        q = card(db, f, f.cid, {"course_id": f.course})
        grade(db, f, f.cid, q, True)
        q = card(db, f, f.cid, {"course_id": f.course})
        grade(db, f, f.cid, q, None, stamp=f.stamp+10, result="partial")
        items = evidence_for(db, f.student.id, at_ms=(f.stamp+21)*1000)
        assert [x["answered_at_ms"] for x in items] == [(f.stamp+10)*1000, f.stamp*1000]
        assert [x["state"] for x in items] == ["partial", "independent"]
        assert items[1]["kind"] == "mastery" and items[1]["answer"]
        db.execute(update(conversations).where(conversations.c.id == f.cid).values(archived=True))
        assert not evidence_for(db, f.student.id)


@pytest.fixture
def history_client(student, accounts):
    # The feature switch belongs to a process. Scope it to the test process and
    # exercise the real app over ASGI even when the shared test server defaults off.
    from fastapi.testclient import TestClient
    from learning.main import app
    with TestClient(app, headers={"X-Learning-Client":"1"}) as client:
        client.post("/api/login", json=dict(name=accounts[0][0], password=accounts[1])).raise_for_status()
        yield client


def test_user_controls_refresh_and_pin_are_separate_from_scores(student, history_client, accounts):
    client = history_client
    from learning.attempt_evidence import evidence_for
    root = "/api/assistant/evidence"
    first = client.get(root).raise_for_status().json()
    assert first["enabled"] and len(first["items"]) == 2
    key = first["items"][0]["id"]
    path = root + "/" + key
    data = {"revision":0, "pinned":True}
    for _ in range(2):
        item = client.patch(path, json=data).raise_for_status().json()
        assert item["pinned"] and item["state"] == "independent" and item["revision"] == 1
    assert [r["id"] for r in client.get(root + "?pinned=true").json()["items"]] == [key]
    assert client.patch(path, json={**data, "pinned":False}).status_code == 409
    item = client.patch(path, json={"revision":1, "kind":"solution", "timing":"before"}).raise_for_status().json()
    assert item["state"] == "assisted" and item["pinned"] and item["correct"]
    assert item["answer"] == first["items"][0]["answer"]
    withdrawn = client.patch(path, json={"revision":2, "kind":"withdraw"}).raise_for_status().json()
    assert withdrawn["state"] == "withdrawn"
    assert client.get(root + "?pinned=true").json()["items"] == []
    with sessions() as db:
        assert len(evidence_for(db, student["owner"])) == 1
    client.put(root + "/settings", json={"enabled":False}).raise_for_status()
    assert client.get(root).json()["items"] == []
    with sessions() as db:
        assert evidence_for(db, student["owner"]) == []
    client.put(root + "/settings", json={"enabled":True}).raise_for_status()
    assert client.get(root).json()["items"][0]["state"] == "withdrawn"
    client.post("/api/login", json=dict(name=accounts[0][1], password=accounts[1])).raise_for_status()
    assert client.get(path).status_code == 404
    assert client.patch(path, json=data).status_code == 404
