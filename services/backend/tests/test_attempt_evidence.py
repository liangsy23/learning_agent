"""Cross-term evidence, independent of the bounded study-now view."""
import time
from uuid import uuid4

import pytest
from sqlalchemy import select, update

from learning import study
from learning.db import Asset, sessions
from learning.workspace_schema import activities
from productivity_fixture import sample_student
from test_mastery_followups import card, fixture, grade  # noqa: F401


@pytest.fixture
def student(client, accounts, monkeypatch, request):
    monkeypatch.setenv("LEARNING_SHARED_MEMORY", "true")
    return sample_student(client, accounts, "independent", request)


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


def test_matching_words_outside_electronics_never_establish_impedance_skills():
    from learning.learning_skills import describe

    for prompt in ("怎么判断两段序列是否匹配？", "判断数据是否匹配。", "求劳动合同补偿金额。",
                   "如何判断网络端口是否匹配？"):
        assert not describe(prompt)["skill_id"].startswith("impedance.")
    assert describe("如何判断阻抗是否匹配？")["skill_id"] == "impedance.match"
    assert describe("怎样判断并联电纳补偿后能否匹配？")["skill_id"] != "impedance.match"
    assert describe("怎么选择串联补偿方向？")["skill_id"] == "impedance.cancel"


def test_incomplete_measurement_is_never_an_ordinary_two_way_distance_problem():
    from learning.learning_skills import describe

    complete = describe("往返时差 0.9 微秒，波速是 2e8 m/s，怎么求断点距离？")
    assert complete["conditions"] == ["round_trip"]
    for prompt in ("未给传播速度，怎么用往返时差测距？", "只有往返时差时如何判断断点位置？",
                   "只有回波往返时差时如何判断断点位置？",
                   "用回波时差求距离，波速不详。", "只有单频驻波比，怎么求断点距离？"):
        operation = describe(prompt)
        assert operation["family"] != complete["family"]
        assert "missing_speed_or_time" in operation["conditions"]


def test_equivalent_units_and_coordinate_order_cannot_create_a_second_variant():
    from learning.learning_skills import describe

    def key(question):
        return describe(question)["variant"]

    assert key("4.70 千欧姆和 100 纳法，求时间常数。") == key("电容0.1μF，R=4700Ω，计算时间常数。")
    first = key("阻抗圆图的等电阻圆 0.6 与电抗弧 −0.8 相交，读出归一化阻抗。")
    assert key("第9题 史密斯图电抗弧为-0.80，电阻圆为0.60，求归一化阻抗。") == first
    assert key("圆图电阻圆 0.6 与电抗弧 +0.8，求阻抗值。") != first
    assert key("阻抗圆图电抗弧 0.6 和电阻圆 0.8 处读出阻抗值。") != key(
        "阻抗圆图电阻圆 0.6 和电抗弧 0.8 处读出阻抗值。")


def test_local_activity_counts_do_not_authorize_detached_notes_for_recall(student):
    from learning.attempt_evidence import visible_sources
    from learning.workspace_schema import notes

    owner, course = student["owner"], student["course"]
    sources = []
    with sessions.begin() as db:
        for origin in ("local", "http://127.0.0.1:1", "retired"):
            note = str(uuid4())
            db.execute(notes.insert().values(id=note, owner=owner, source={"course_id": course},
                                            origin=origin, document=str(uuid4())))
            sources.append({"note_id": note, "course_id": course})
        assert list(visible_sources(db, owner, sources)) == [None] * 3
        summary = list(visible_sources(db, owner, sources, activity_summary=True))
        assert summary[0]["course_id"] == course and summary[1:] == [None, None]
        assert list(visible_sources(db, str(uuid4()), sources, activity_summary=True)) == [None] * 3


def test_known_quantities_do_not_replace_the_requested_operation():
    from learning.learning_skills import describe

    assert describe("已知截止频率，求时间常数")["skill_id"] == "rc.tau"
    assert describe("已知时间常数，计算截止频率")["skill_id"] == "rc.cutoff"
    assert describe("给出RC电路时间常数，求电流。")["skill_id"] != "rc.tau"
    assert describe("已知电缆长度和往返时差，求传播速度")["skill_id"] != "echo.distance"
    assert describe("一阶 RL 的时间常数是多少？")["skill_id"] != "rc.tau"


def test_backend_probe_excludes_the_same_point_seen_in_a_normal_quiz(monkeypatch):
    from learning import teaching_probe
    from learning.learning_skills import describe

    current = describe("从史密斯圆图读归一化阻抗")
    old = describe("从阻抗圆图读出电阻圆0.7与电抗弧-0.8处的归一化阻抗")
    points = iter([[0.7, -0.8], [0.7, 0.8]])
    monkeypatch.setattr(teaching_probe, "generate", lambda _: {"prompt": "圆图红点", "point": next(points)})
    item = teaching_probe.next_item(current, {old["variant"]})
    assert item["point"] == [0.7, 0.8]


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


def test_week_and_practice_use_current_permissions_versions_and_exact_operation(student):
    from learning.attempt_evidence import evidence_for, next_steps
    from learning.study_progress import course_map, progress, weekly
    from learning.classroom_schema import lessons
    owner, course, lesson = student["owner"], student["course"], student["lesson"]
    now = int(time.time())
    with sessions.begin() as db:
        catalog = course_map(db, owner, now, "Asia/Shanghai")
        base = db.execute(select(activities).where(activities.c.id == student["activities"][0])).mappings().one()

        def quiz(age, prompt, right, *, asset="slides", changed=False, old=False):
            source = {"course_id":course, "asset_id":student["files"][asset], "lesson_id":lesson, "page":1}
            source["file_revision"] = str(uuid4()) if changed else source["asset_id"]
            stamp = (now - age) * 1000
            db.execute(activities.insert().values(id=str(uuid4()), owner=owner, kind="quiz", source=source,
                product={**base.product, "question":prompt, "version":2},
                answer=dict(choice=int(not right), correct=right, assistance="none", version=1 if old else 2),
                created=stamp-1000, touched_at=stamp, answered_at=stamp))

        quiz(4200, "归一化阻抗圆图的电阻圆1与电抗弧0.2，读出阻抗。", False)
        quiz(3900, "推导史密斯圆图的等电阻圆。", False)
        quiz(3200, "归一化阻抗圆图的电阻圆1.5与电抗弧0.3，读出阻抗。", True, asset="supplement")
        quiz(2200, "计算截止频率。", False, changed=True)
        quiz(1900, "计算截止频率。", False, old=True)
        facts = progress(db, owner, now, catalog)
        assert len(facts["history"]) == 3 and len(facts["latest"]) == 2
        assert "有 1 组题" in weekly(facts, now, catalog)
        assert next_steps(evidence_for(db, owner)) == ["推导圆图关系"]
        db.execute(lessons.update().where(lessons.c.id == lesson).values(cancelled=True))
        assert progress(db, owner, now, catalog)["history"] == []
        assert not [r for r in evidence_for(db, owner) if r["source"].get("lesson_id") == lesson]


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
