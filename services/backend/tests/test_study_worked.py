"""A demonstration never counts as a correct attempt, even across devices."""
import asyncio
import json

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from learning import agent_store, agent_worker, study_execution, study_review, study_skills
from learning.agent_schema import runs
from learning.study_chat import topic_reply
from learning.db import Binding, sessions
from learning.learning_intent import explicit_skill
from learning.runtime_json import structured_reply
from learning.study_progress import course_map, progress
from learning.study_suggestions import Plan
from learning.workspace_schema import activities
from test_continuity import case  # noqa: F401
from test_practice_chat import student, start, ITEMS  # noqa: F401
from test_study_guide import room, begin, choose, local, GOAL, LESSON, QUIZ, SOURCE  # noqa: F401


EXAMPLE = dict(problem="一个二元对称信道一定发生翻转。若收到 011，原输入是什么？",
    steps=[dict(question="输出如何得到？", hint="哪条规律始终成立？", result="每一位都翻转。",
                reason="翻转概率为 1，对每一位都成立。"),
           dict(question="怎样从 011 恢复输入？", hint="连续翻转两次会怎样？", result="原输入为 100。",
                reason="对 011 的每一位取反就还原了。")],
    check="把 100 再经过一次翻转，核对输出确实为 011。", basis="source")


@pytest.mark.parametrize("text,expected", [
    ("用一道例题讲解信道容量", "worked"), ("来道例题", "worked"),
    ("分步讲解这道题。题目：p=1/2，求容量。", "worked"), ("这道题一步步讲讲", "worked"),
    ("先不要给我讲例题", None), ("“用一道例题讲解”是什么意思？", None),
    ("比如说，给我一道例题", None), ("能不能用例题讲解？", None),
])
def test_example_is_a_request_not_a_mention(text, expected):
    assert explicit_skill(text) == expected


def test_native_memory_suffix_is_not_a_second_json_document():
    value = {**EXAMPLE, "problem": "讨论 ⟦a｜b⟧ 与 `x` 的含义"}
    raw = json.dumps(value, ensure_ascii=False)
    for text in (raw, raw + "\n⟦ 例题｜已给出：推导｜锚点：p ⟧", raw + "⟦ 例题｜状态：已完成 ⟧",
                 "```json\n" + raw + "\n```\n<!-- 〚 topic | done 〛 -->"):
        assert json.loads(structured_reply(text)) == value
    for invalid in (raw + " 其他内容", raw + raw, raw + "⟦x⟧", raw + " <tool_call>"):
        with pytest.raises(ValueError):
            json.loads(structured_reply(invalid))


def test_examples_keep_the_basis_and_have_distinct_steps():
    checked = study_skills.verify_product("worked", EXAMPLE, "", general=True)
    assert checked["basis"] == "general" and EXAMPLE["basis"] == "source"
    first, second = EXAMPLE["steps"]
    for delta in (dict(steps=[first]), dict(steps=[first, first]), dict(check=" "),
                  dict(steps=[first, {**second, "hint":second["result"]}])):
        with pytest.raises(ValidationError):
            study_skills.verify_product("worked", {**EXAMPLE, **delta}, SOURCE)


def test_preview_omits_solution_but_an_example_can_still_be_saved(client, student):
    from test_study_skills import complete_skill
    path, item = complete_skill(client, "worked", EXAMPLE, text="用一道例题讲解二元对称信道")
    preview = client.get(path).json()["messages"][-1]["text"]
    assert preview == EXAMPLE["problem"]
    assert item["product"]["steps"] == EXAMPLE["steps"]
    assert EXAMPLE["check"] in study_skills.public_text("worked", item["product"])


def test_note_shortcut_is_scoped_to_owner_binding_and_edge(client, room):
    from learning.study import link_saved_notes
    from learning.workspace_schema import notes
    from test_continuity import uid

    owner = room["owner"]
    ex, graph = uid(), uid()
    cards = [{"id":ex, "kind":"worked"}, {"id":graph, "kind":"graph", "product":{"edges":[{}, {}]}}]
    with sessions.begin() as db:
        current = db.get(Binding, owner)
        other = db.scalars(select(Binding).where(Binding.owner != owner)).first()

        def connect(who, origin, aid, **fields):
            key = uid()
            db.execute(notes.insert().values(owner=who, origin=origin, document=uid(), id=key,
                                             source=dict(activity_id=aid, **fields)))
            return key

        n1 = connect(owner, current.deeptutor, ex)
        n2 = connect(owner, current.deeptutor, graph, edge_index=0)
        connect(other.owner, current.deeptutor, ex)
        connect(owner, "http://old", graph, edge_index=1)
        connect(owner, current.deeptutor, graph, edge_index=2)
        link_saved_notes(db, owner, cards)
        assert cards[0]["saved_notes"] == {"whole": n1}
        assert cards[1]["saved_notes"] == {"0": n2}
        db.execute(notes.delete().where(notes.c.id == n1))
        connect(owner, current.deeptutor, graph, edge_index=0)
        for card in cards:
            del card["saved_notes"]
        link_saved_notes(db, owner, cards)
        assert not any("saved_notes" in item for item in cards)


def test_answer_like_hint_never_shown_even_if_reviewer_misses_it(monkeypatch):
    first, second = EXAMPLE["steps"]
    leaked = {**EXAMPLE, "steps": [{**first, "hint":"所有比特都会翻转，不用再判断。"}, second]}
    attempts = []

    def review(url, owner, session, prompt, schema, trigger, **kwargs):
        attempts.append(kwargs.get("session_thinking"))
        if len(attempts) == 1:
            return schema.model_validate_json("invalid reply")
        assert "需要改写提示" in prompt
        return schema(verdict="pass")

    monkeypatch.setattr(study_review, "generate", review)
    shown = study_review.inspect("local", "owner", "worked", SOURCE, leaked)
    assert attempts == ["off", "off"]
    assert shown["steps"][0] == {**first, "hint":""} and shown["steps"][1] == second
    assert leaked["steps"][0]["hint"]


def test_no_subject_asks_once_and_a_bare_topic_resumes_only_here(client, student):
    key, lease, path = start(client, "来道例题")
    cid = path.rsplit("/", 1)[-1]
    owner = agent_store.load_execution(key, lease)[0]["owner"]
    asyncio.run(agent_worker.execute(key, lease))
    message = client.get(path).json()["messages"][-1]
    assert message["data"]["study_need"] == "worked"
    assert "知识点" in message["text"] and "study_retry" not in message["data"]
    for text in ("算了", "你是谁", "今天有什么课", "明天有课吗？", "先不学"):
        with sessions() as db:
            assert not topic_reply(db, owner, cid, text)
    unrelated, lock, _ = start(client, "信道容量")
    assert "study_skill" not in agent_store.load_execution(unrelated, lock)[0]["payload"]
    agent_store.finish(unrelated, lock, "cancelled", "")
    next_id, lock, _ = start(client, "信道容量", cid)
    run, _ = agent_store.load_execution(next_id, lock)
    assert run["payload"]["study_skill"] == "worked"
    with sessions() as db:
        data = study_skills.input_for(db, run)
        assert data["general"] and "信道容量" in data["request"]
    agent_store.finish(next_id, lock, "cancelled", "")


def demonstration(client, room):
    root, first, done, path = begin(client, room)
    assert choose(first, "layers") == "chosen"
    done(LESSON)
    run, call, finish, _ = begin(client, room, "来道例题", path)
    assert run["payload"]["guide_request"]["mode"] == "worked"
    assert choose(call) == "needs_example"
    assert choose(call, "worked") == "chosen"
    data = finish(EXAMPLE)["data"]
    assert data["study_guide"]["root"] == root["id"]
    return data["activities"][0], path


def test_resume_example_progress_is_monotone_owned_and_not_a_grade(room, client, student):
    card, path = demonstration(client, room)
    owner, now = room["owner"], room["now"]
    url = ITEMS + "/" + card["id"] + "/reveal"
    for n in (True, "1", 0, 3):
        assert client.post(url, json={"count":n}).status_code == 422
    student(1)
    assert client.post(url, json={"count":1}).status_code == 404
    student()
    first = client.post(url, json={"count":1}).json()["answer"]
    assert first == {"revealed":1, "revision":1}
    reopened = local(client, "接着上次复习")["data"]["activities"][0]
    assert reopened["id"] == card["id"] and reopened["answer"] == first
    with sessions() as db:
        item = Plan(db, owner, now+3, manual=True).view()["item"]
        assert "第 2 步" in str(item)
    for n in (2, 1, 2):
        assert client.post(url, json={"count":n}).json()["answer"] == {"revealed":2, "revision":2}
    second, call, finish, _ = begin(client, room, "考考我", path)
    with sessions() as db:
        assert db.scalar(select(activities.c.answered_at).where(activities.c.id == card["id"])) is None
        facts = progress(db, owner, now+4, course_map(db, owner, now+4, "Asia/Shanghai"))
        assert facts["latest"] == []
        prompt = study_execution.guidance(db, second, now+5)
        detail = json.loads(prompt.splitlines()[-1])["接续依据"]
        assert detail["已展示的例题"] == EXAMPLE["problem"]
        assert detail["查看到第几步（不等于做对）"] == 2 and "作答" not in detail
    assert choose(call) == "chosen"
    finish()


def test_short_request_uses_fresh_course_evidence_without_other_courses(room, client):
    run, _, end, _ = begin(client, room, GOAL + "现在只有五分钟，先摸摸我的底。", dispatched=False)
    req = run["payload"]["guide_request"]
    assert req.get("brief") and req["mode"] == "test"
    with sessions() as db:
        prompt = study_execution.guidance(db, run, room["now"]+2)
        context = json.loads(prompt.splitlines()[-1])
        assert "本轮实时资料" in context and context["本课程近期作答"] == []
        assert "别的课程秘密" not in prompt and "二元对称" in prompt
    end(state="cancelled")


def test_selected_skill_reuses_exact_page_and_still_checks_before_publish(room, client, monkeypatch):
    root, call, finish, path = begin(client, room)
    assert choose(call, "layers") == "chosen"
    first = finish(LESSON)["data"]["activities"][0]
    seen = []

    def generate(run):
        src = run["payload"]["source_info"]
        assert src["quote"] == SOURCE and src["page"] == first["source"]["page"]
        assert src["asset_id"] == first["source"]["asset_id"]
        return EXAMPLE if run["payload"]["study_skill"] == "worked" else QUIZ

    def check(url, owner, kind, ref, product, **fields):
        assert owner == room["owner"] and ref == SOURCE
        seen.append((kind, fields.get("example")))
        return product

    monkeypatch.setattr(study_execution, "generate_for_chat", generate)
    monkeypatch.setattr(study_review, "inspect", check)
    anchor = root["id"]
    for intent, target in [("worked","worked"), ("test","quiz")]:
        key, lease, _ = start(client, "由当前学习卡片发起", path.rsplit("/", 1)[-1],
            config=dict(auto_route=True, study=dict(guide_action=intent, guide_run=anchor)))
        run, _ = agent_store.load_execution(key, lease)
        assert run["payload"]["guide_step"]["skill"] == target
        asyncio.run(agent_worker.execute(key, lease))
        data = client.get(path).json()["messages"][-1]["data"]
        assert data["study_guide"]["root"] == root["id"]
        assert data["activities"][0]["kind"] == target
        assert "correct" not in data["activities"][0]["product"]
        anchor = key
    assert seen == [("worked",None), ("quiz",EXAMPLE["problem"])]


@pytest.mark.parametrize("decisions,accepted", [(["repeat","pass"],True), (["wrong"],False),
                                                (["repeat","repeat"],False)])
def test_only_cosmetic_repetition_gets_a_second_try(room, client, monkeypatch, decisions, accepted):
    card, path = demonstration(client, room)
    client.post(ITEMS + "/" + card["id"] + "/reveal", json={"count":2}).raise_for_status()
    run, call, finish, _ = begin(client, room, "考考我", path)
    assert choose(call) == "chosen"
    owner = room["owner"]
    with sessions() as db:
        origin = db.get(Binding, owner).qwenpaw
        run = db.execute(select(runs).where(runs.c.id == run["id"])).mappings().one()
    attempts, checks = [], []

    def make(task):
        assert task["previous_problem"] == EXAMPLE["problem"]
        assert EXAMPLE["check"] not in str(task["payload"])
        assert "保留关键条件" not in task["payload"]["skill_request"]
        assert task.get("rejected_question") == (QUIZ["question"] if attempts else None)
        assert QUIZ["explanation"] not in str(task["payload"])
        attempts.append(task["payload"]["skill_request"])
        return QUIZ

    def verify(url, who, session, prompt, schema, trigger, **kwargs):
        assert schema == study_review.TransferSolution
        assert EXAMPLE["problem"] in prompt and EXAMPLE["check"] not in prompt
        assert QUIZ["explanation"] not in prompt and '"correct"' not in prompt
        decision = decisions[len(checks)]
        checks.append(session)
        return schema(index=2 if decision == "wrong" else QUIZ["correct"], unique=True,
                      explanation="由定义判断。", different=decision != "repeat")

    monkeypatch.setattr(study_execution, "generate_for_chat", make)
    monkeypatch.setattr(study_review, "generate", verify)
    result = study_execution.prepare_product(run, origin, lambda: True)
    assert bool(result.get("guide_product")) == accepted
    if decisions == ["repeat", "repeat"]:
        assert result["guide_failure"] == study_execution.TOO_CLOSE
    assert len(set(checks)) == len(attempts) == len(decisions)
    if len(attempts) > 1:
        assert attempts[0] != attempts[1]
    finish(state="cancelled")
