"""The same question must change with the learner, not with a name or file title."""
import asyncio
import json
import time
from uuid import uuid4

import pytest
from sqlalchemy import select, update

from learning import agent_store as store, agent_worker
from learning.agent_schema import conversations, events, runs
from learning.db import Binding, Asset, sessions
from learning.workspace_schema import activities
from productivity_fixture import sample_student
from test_attempt_evidence import student, history_client  # noqa: F401


def uid():
    return str(uuid4())


def turn(s, **extra):
    return dict(id=uid(), owner=s["owner"], capability="chat", engine="qwenpaw",
        created=int(time.time()*1000)+1, text="我只有十五分钟，这道匹配题从哪里开始？",
        payload={"source":dict(course_id=s["current"], asset_id=s["files"]["target"], page=1), **extra})


@pytest.mark.parametrize("profile,expected,count", [
    ("independent", "skip", 2), ("helped", "probe", 1), ("empty", "probe", 0)])
def test_same_current_material_three_histories(client, accounts, profile, expected, count, monkeypatch, request):
    from learning.personal_teaching import decide
    from learning.followup_evidence import course_review
    from learning.study_execution import guidance
    monkeypatch.setenv("LEARNING_SHARED_MEMORY", "true")
    s = sample_student(client, accounts, profile, request)
    run = turn(s)
    with sessions() as db:
        plan = decide(db, run)
        assert plan["stage"] == expected and plan["operation"]["skill_id"] == "impedance.read"
        assert len(plan["records"]) == count and plan["source"]["course_id"] == s["current"]
        assert plan["common"] and plan["change"] and plan["limit"]
        prior = course_review(db, run)
        assert prior["mode"] == "transfer" and prior["teaching"]["stage"] == expected
        assert ("先找等电阻圆" in json.dumps(prior, ensure_ascii=False)) == (count > 0)
        assert "期末" not in str(prior)
        assert not decide(db, {**run, "payload":{}})
        assert not decide(db, {**run, "payload":{"source":{"course_id":s["other"],"asset_id":s["files"]["target"]}}})
        guided = turn(s, guide_request={"course_id":s["current"], "mode":"auto"})
        guided["conversation_id"] = uid()
        assert decide(db, guided)["stage"] == expected
        assert expected in str(guidance(db, guided, int(time.time())))
        monkeypatch.setenv("LEARNING_SHARED_MEMORY", "false")
        # Personal study history and the cross-chat mirror are independent.
        assert decide(db, run)["stage"] == expected
    client.put("/api/assistant/evidence/settings", json={"enabled": False}).raise_for_status()
    with sessions() as db:
        assert decide(db, run) is None


def test_incomplete_or_unrelated_steps_do_not_trigger_a_numeric_or_electrical_lesson(student):
    from learning.personal_teaching import decide

    current = turn(student, source=dict(course_id=student["other"], asset_id=student["files"]["other"], page=7))
    with sessions() as db:
        assert decide(db, {**current, "text":"这题从哪里开始？"})["operation"]["skill_id"] == "scale.length"
        for question in ("带我判断两段序列是否匹配。", "未给传播速度，怎么做回波测距？"):
            assert decide(db, {**current, "text":question}) is None


def test_stale_new_mistake_duplicate_reflection_and_assessment(student, history_client):
    from learning.personal_teaching import decide
    from learning import study
    s, run = student, turn(student)
    with sessions.begin() as db:
        assert decide(db, run)["stage"] == "skip"
        assert decide(db, {**run, "created":run["created"] + 500*86400000})["stage"] == "probe"
        a, b = [study.owned(db, s["owner"], key) for key in s["activities"]]
        db.execute(update(activities).where(activities.c.id == a.id).values(product={**a.product, "question":b.product["question"]}))
        assert decide(db, run)["stage"] == "probe"
        db.execute(update(activities).where(activities.c.id == a.id).values(product=a.product))
        old = study.reflect(db, b, study.Reflection(kind="disputed", revision=0))
        assert decide(db, run)["stage"] == "probe"
        study.reflect(db, study.owned(db, s["owner"], b.id), study.Reflection(kind="clear", revision=old["revision"]))
        assert decide(db, run)["stage"] == "skip"
        db.execute(activities.insert().values(id=uid(), kind="quiz", owner=s["owner"], created=run["created"]-2000,
            product={**a.product,"question":"归一化阻抗圆图读出电阻圆 0.9 和电抗弧 0.1 处的阻抗。"},
            source=a.source, answered_at=run["created"]-10, answer=dict(choice=1, correct=False, assistance="none")))
        assert decide(db, run)["stage"] == "probe"
        assert not decide(db, turn(s, assessment_rule={"state":"restricted"}))
        assert not decide(db, {**run, "text":"只要最终数值，不用讲步骤"})
        db.execute(update(Asset).where(Asset.id == s["files"]["target"]).values(course_id=s["other"]))
        assert not decide(db, run)


def attach_run(s, text=None):
    run = turn(s)
    cid, key, lease = uid(), uid(), uid()
    with sessions.begin() as db:
        origin = "http://127.0.0.1:1/" + uid()
        db.add(Binding(owner=s["owner"], qwenpaw=origin, deeptutor=origin, tool_digest=uid()))
        db.flush()
        store.create_conversation(db, s["owner"], cid, "变式复测")
        store.enqueue(db, s["owner"], cid, key, text or run["text"], "qwenpaw", "chat", run["payload"])
        db.execute(update(runs).where(runs.c.id == key).values(lease=lease, state="running"))
    return cid, key, lease


def run_chat(monkeypatch, key, lease, check, prompt_log):
    from learning import agent_files, agent_recall, transfer_review, agent_schedules, workspace
    from learning.library_schema import pages

    class Adapter:
        def __init__(self, ref):
            pass

        async def stream(self, *args):
            prompt_log.append(str(args))
            yield {"kind":"answer", "data":{"text":"待复核的迁移草稿"}}
            yield {"kind":"result", "data":{"response":"未通过校验的工具结果"}}
            yield {"kind":"terminal", "data":{"answer":"待复核的迁移草稿", "state":"completed"}}

        async def detail(self):
            return {}

        async def close(self):
            pass

    async def nothing(*args, **kwargs):
        return []

    def page_text(db, owner, key, page):
        return {"text":db.scalar(select(pages.c.body).where(pages.c.asset_id == key, pages.c.page == page))}

    monkeypatch.setattr(workspace, "read_page", page_text)
    monkeypatch.setattr(agent_schedules, "collect_schedule_results", nothing)
    monkeypatch.setattr(agent_worker, "QwenPaw", Adapter)
    monkeypatch.setattr(agent_recall, "recall", nothing)
    monkeypatch.setattr(agent_recall, "synchronize", nothing)
    monkeypatch.setattr(agent_files, "capture_files", nothing)
    monkeypatch.setattr(transfer_review, "review_transfer", check)
    asyncio.run(agent_worker.execute(key, lease))


@pytest.mark.parametrize("withdraw", [False, True])
def test_original_reason_in_worker_request_and_late_revocation(student, history_client, monkeypatch, withdraw):
    s, client = student, history_client
    cid, key, lease = attach_run(s)
    log = []

    def review(*args):
        assert args[4]["teaching"]["stage"] == "skip"
        if withdraw:
            client.patch("/api/assistant/evidence/quiz:" + s["activities"][0],
                         json={"revision":0, "kind":"withdraw"}).raise_for_status()
        return "从串联补偿方向开始。"

    run_chat(monkeypatch, key, lease, review, log)
    assert "先找等电阻圆" in str(log)
    with sessions() as db:
        row = db.execute(select(runs).where(runs.c.id == key)).mappings().one()
        assert "待复核" not in row.answer
        feed = db.scalars(select(events.c.data).where(events.c.run_id == key)).all()
        assert "未通过校验" not in str(feed) and "待复核" not in str(feed)
        if withdraw:
            assert row.state == "failed" and not row.answer
            return
        assert row.state == "completed" and row.answer == "从串联补偿方向开始。"
    url = "/api/agent/teaching/" + key
    result = client.get(url).raise_for_status().json()
    assert result["stage"] == "skip" and len(result["records"]) == 2
    assert result["source"]["name"].endswith(".pdf")
    assert client.get("/api/assistant/evidence/"+result["records"][0]["id"]).json()["source"]["name"].endswith(".pdf")
    assert client.get("/api/agent/conversations/"+cid).json()["messages"][-1]["data"]["teaching"]["run_id"] == key
    client.patch("/api/assistant/evidence/quiz:"+s["activities"][0],
                 json={"revision":0,"kind":"hint"}).raise_for_status()
    assert client.get(url).status_code == 409
    assert "从串联补偿方向开始" not in client.get("/api/agent/runs/" + key).text
    assert "从串联补偿方向开始" not in client.get("/api/agent/conversations/" + cid).text
    assert "teaching" not in str(client.get("/api/agent/conversations/"+cid).json()["messages"][-1]["data"])


def test_diagnostic_remediates_one_step_and_resumes_after_fresh_item(student, history_client, monkeypatch):
    from learning.teaching_schema import decisions
    s, client = student, history_client
    client.patch("/api/assistant/evidence/quiz:"+s["activities"][0],
                 json={"revision":0,"kind":"hint"}).raise_for_status()
    cid, key, lease = attach_run(s)
    run_chat(monkeypatch, key, lease, lambda *args: "先做一个新点位。", [])
    url = "/api/agent/teaching/" + key
    view = client.get(url).raise_for_status().json()
    for i, stage in enumerate(("repair", "resume")):
        question = view["probe"]
        assert "correct" not in question and "answer" not in question
        with sessions() as db:
            solution = db.scalar(select(decisions.c.exercise).where(decisions.c.run_id == key))["correct"]
        data = {"request_id":uid(), "revision":view["revision"], "choice":solution if i else (solution+1)%4}
        assert client.post(url+"/answer", json={**data, "score":1}).status_code == 422
        result = client.post(url+"/answer", json=data).raise_for_status().json()
        assert client.post(url+"/answer", json=data).raise_for_status().json() == result
        assert client.post(url+"/answer", json={**data, "request_id":uid()}).status_code == 409
        assert result["stage"] == stage
        if not i:
            assert "电抗" in result["feedback"] and result["probe"]["prompt"] != question["prompt"]
            assert question["image"].startswith("data:image/png;base64,")
            assert result["probe"]["image"] != question["image"]
        else:
            assert result["source"]["asset_id"] == s["files"]["target"] and not result.get("probe")
        view = result
    assert client.get(url).json()["stage"] == "resume"
    with sessions.begin() as db:
        raw = db.scalar(select(runs.c.payload).where(runs.c.id == key))
        old = {**raw, "source_info":{"excerpt":"旧文档中\x00含控制字符"}}
        db.execute(update(runs).where(runs.c.id == key).values(payload=old))
        from learning.attempt_evidence import evidence_for
        assert len([r for r in evidence_for(db,s["owner"]) if r["kind"]=="probe"]) == 2
        # The legacy JSON still contains the original character after reading.
        assert db.scalar(select(runs.c.payload).where(runs.c.id == key)) == old
    with sessions.begin() as db:
        db.execute(update(conversations).where(conversations.c.id == cid).values(archived=True))
    assert client.get(url).status_code == 404


def test_another_owner_cannot_open_or_answer_and_guidance_waits_for_probe(student, history_client, accounts, monkeypatch):
    from fastapi.testclient import TestClient
    from learning.main import app
    from learning import study_execution
    from learning.personal_teaching import decide

    s = student
    aid = s["activities"][0]
    history_client.patch("/api/assistant/evidence/quiz:" + aid, json={"revision":0, "kind":"hint"}).raise_for_status()
    cid, key, lease = attach_run(s)
    with sessions.begin() as db:
        raw = db.scalar(select(runs.c.payload).where(runs.c.id == key))
        payload = dict(raw, guide_request={"course_id":s["current"], "mode":"auto"})
        db.execute(update(runs).where(runs.c.id == key).values(payload=payload))
        assert decide(db, {**turn(s), "payload":{"source":{"course_id":s["current"]}}})["stage"] == "probe"
    monkeypatch.setattr(study_execution, "prepare_product",
                        lambda *args: pytest.fail("A probe must not also generate a worked solution"))
    sent = []
    run_chat(monkeypatch, key, lease, lambda *args: "核对新点位。", sent)
    url = "/api/agent/teaching/" + key
    assert "本次教学起点" in str(sent) and "先找等电阻圆" in str(sent)
    assert history_client.get(url).raise_for_status().json()["stage"] == "probe"
    with TestClient(app, headers={"X-Learning-Client":"1"}) as other:
        other.post("/api/login", json=dict(name=accounts[0][1], password=accounts[1])).raise_for_status()
        assert other.get(url).status_code == 404
        assert other.post(url+"/answer", json={"request_id":uid(), "revision":0, "choice":1}).status_code == 404
    history_client.put("/api/assistant/evidence/settings", json={"enabled":False}).raise_for_status()
    assert history_client.get(url).status_code == 409
    assert history_client.get("/api/agent/conversations/"+cid+"/search", params={"q":"核对新点位"}).json() == []


def test_generated_probes_have_unique_choices_and_no_public_solution():
    from learning.personal_teaching import OPERATIONS
    from learning.teaching_probe import generate, public
    import random

    class Params(random.Random):
        def randint(self, a, b):
            return n if a == 3 else m

    rng = Params(7)
    for skill in OPERATIONS:
        for i, (n, m) in enumerate((n, m) for n in range(3,34) for m in range(2,9)):
            candidate = generate(skill, rng)
            assert len(set(candidate["options"])) == 4 and 0 <= candidate["correct"] < 4
            if i == 0:
                shown = public(candidate)
                assert shown["prompt"] and set(shown) <= {"prompt", "options", "image"}


def test_deeptutor_control_bytes_fall_back_to_same_immutable_page(student, monkeypatch):
    from learning import workspace
    monkeypatch.setattr(workspace, "unit_text", lambda *args: "M\x00乱码")
    with sessions() as db:
        page = workspace.checked_unit_text(db, {"asset_id":student["files"]["target"]}, 1)
        assert "阻抗匹配" in page and "\x00" not in page
        assert workspace.checked_unit_text(db, {"asset_id":student["files"]["target"]}, 2) == ""
