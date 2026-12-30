"""Whole-library page lookup and learning without trusting client-supplied spans."""
import asyncio
import json
import time
from types import SimpleNamespace

import pytest
from sqlalchemy import delete, select, update

from learning import agent_store, agent_worker, library_index, library_scan
from learning.agent_schema import events, messages, runs
from learning.course_match import infer_course
from learning.db import Asset, sessions
from learning.library_schema import documents, pages, scans
from learning.study_decision import read_page
from learning.study_pages import wants_pages
from learning.study_retrieval import excerpt, retrieve, topics
from learning.study_tools import inventory
from test_continuity import case, uid  # noqa: F401
from test_practice_chat import student, start  # noqa: F401
from test_study_guide import asset, begin, choose, local, room, SOURCE  # noqa: F401

GOAL = "我下周三考通信原理，帮我准备一下，按老师课件来。"
FIND = "帮我找一下通信原理课件里讲广义平稳判别的那一页。"
LESSON = "广义平稳的判别。广义平稳又叫宽平稳。均值为常数，自相关函数只依赖时间差，应有有限的二阶矩。"
SCOPE = "期末考试范围已经确认。本次只考广义平稳的判别和时间平移。不考功率谱密度、贝叶斯估计。"


def seed(room):
    owner, cid = room["owner"], room["cid"]
    with sessions.begin() as db:
        for i in range(14):
            asset(db, owner, cid, f"第{i+1}讲课后例题。", f"{i:02d}.pdf")
        asset(db, owner, cid, "上学期考试范围为功率谱密度。", "00 期末范围.txt")
        asset(db, owner, cid, "上学期考试只考似然估计。", "01 期末范围.txt")
        asset(db, owner, cid, "这里我们只考察典型序列，本次计算不考虑噪声。", "知识点.pdf")
        scope = asset(db, owner, cid, SCOPE, "随堂记录.pdf")
        aid = asset(db, owner, cid, "目录 广义平稳的判别、功率谱密度", "第六讲.pdf")
        db.execute(pages.insert().values(asset_id=aid, page=14, body=LESSON, folded=LESSON,
                                         pairs=library_index.page_pairs(LESSON)))
        asset(db, owner, cid, LESSON, "第六讲重份.pdf")
        asset(db, owner, room["other"], LESSON + "另一门课", "第六讲.pdf")
        hidden = asset(db, owner, cid, LESSON + "隐私", "01 隐藏.pdf")
        db.execute(update(Asset).where(Asset.id == hidden).values(internal_snapshot=True))
    return aid, scope


def test_resolve_aliases_nested_names_and_true_ambiguity():
    cat = {1: dict(course="随机信号分析与处理", current=True),
           2: dict(course="信号分析与处理", current=True),
           3: dict(course="数字电路与逻辑设计", current=False)}
    assert infer_course(cat, "下周考随机信号分析与处理") == 1
    assert infer_course(cat, "随机信号的课件") == 1
    assert infer_course(cat, "信号分析与处理") == 2
    assert infer_course(cat, "随机信号分析与处理和信号分析与处理") is None
    assert infer_course(cat, "数电 D 触发器") == 3
    assert infer_course(cat, "数电和随机信号怎么安排") is None
    cat[4] = dict(course="数字电子技术", current=True)
    assert infer_course(cat, "下周考数电") is None
    assert infer_course({1: dict(course="高等数学")}, "如何提高数学成绩") is None
    terms = {1: dict(course="通信原理", current=True), 2: dict(course="通信原理", current=False),
             3: dict(course="通信原理与应用", current=True)}
    assert infer_course(terms, "通信原理" * 100) == 1
    assert infer_course(terms, "通信原理与应用") == 3
    assert infer_course(terms, "通信原理与应用、通信原理") is None


def test_course_locative_suffix_does_not_split_keywords():
    assert "傅里叶变换" in topics("帮我看看信号分析课件里关于傅里叶变换的内容", "信号分析")
    assert "连续信号" in topics("数电课件里的连续信号是指什么", "数字电路")
    assert "定义" not in topics("杜撰名词的定义和例题在哪一页")
    assert "机器学习" in topics("老师有讲过机器学习吗")


def test_preserve_short_latin_qualifiers(room):
    owner, cid = room["owner"], room["cid"]
    with sessions.begin() as db:
        asset(db, owner, cid, "T 触发器又叫翻转触发器，T 为高电平时，触发沿到来后输出翻转。", "另一种.pdf")
        aid = asset(db, owner, cid, "D触发器在触发沿锁存数据，注意采样时刻。", "课堂.pdf")
        hits = retrieve(db, owner, cid, "帮我翻到 D 触发器的那页")
        assert [m["_id"] for m in hits] == [aid]
        assert not retrieve(db, owner, cid, "JK触发器在哪一页")


@pytest.mark.parametrize("line", [FIND, "数电 D 触发器在哪一页？", "帮我找一下随机信号的考试范围原文。",
    "我记得老师说过这次不考功率谱密度，帮我找找随机信号的考试范围原文。"])
def test_page_request(line):
    assert wants_pages(line)


@pytest.mark.parametrize("line", ["先别找课件原文", "翻译这句话：D触发器在哪页", "找出在哪一页并给我出两道题",
    "如果我要你找一下范围原文会怎样", "老师说“在哪一页”", "这页怎么推导？", "课件上这句话是什么意思",
    "这个定义在哪页，顺便算一下第二题", "傅里叶变换在哪一页，帮我推导出来"])
def test_leave_discussion_and_compound_requests_to_agent(line):
    assert not wants_pages(line)


def test_subject_ending_in_bie_is_not_a_prohibition():
    from learning.learning_intent import explicit_skill
    for topic in ("广义平稳判别", "图像识别", "两种调制的区别", "变量类别"):
        assert explicit_skill("给我画一个" + topic + "的知识图谱") == "graph"
    for text in ("请别画图谱", "这部分别出题，别画知识图谱", "先别给我做知识图谱",
                 "画一个图谱，算了，别画了", "你能不能画一个知识图谱"):
        assert explicit_skill(text) is None


def test_initial_challenge_cannot_give_away_the_rule():
    from learning.study_execution import introduction
    why = "正边沿触发器只在时钟上升沿采样。"
    for skill in ("quiz", "worked", "socratic", "flashcards"):
        text = introduction({"skill": skill, "why": why})
        assert text and why not in text


def test_exact_offsets_and_cjk_gaps():
    body = "德 文 ß" * 140 + "复 习 这里的考 点" + "结 尾" * 160
    found = excerpt(body, "考点")
    start = found["start"]-1
    assert start > 0 and body[start:start+400] == found["excerpt"] and "考 点" in found["excerpt"]
    assert library_index.page_pairs("ab a1") == ["a1", "ab"]
    assert library_index.page_pairs("".join(chr(0x4e00+i) for i in range(4000))) == ["*"]


def test_ranker_and_native_tool_with_old_new_and_duplicate_pages(room, client):
    owner, cid = room["owner"], room["cid"]
    first, scope = seed(room)
    def ids():
        with sessions() as db:
            return retrieve(db, owner, cid, GOAL, course_name="通信原理", include_scope=True)
    before = ids()
    assert [d["_id"] for d in before if d["role"] == "scope"] == [scope]
    assert before[0]["pages"][0]["excerpt"] == LESSON
    assert str(before).count(LESSON) == 1 and "隐私" not in str(before) and "另一门课" not in str(before)
    while library_index.fill_pairs():
        pass
    assert ids() == before
    run, call, _, _ = begin(client, room)
    ranked = call("materials", course="通信原理", query=FIND, ranked=True)
    assert ranked["files"][0]["pages"][0]["excerpt"] == LESSON
    assert "evidence" in ranked["files"][0]["pages"][0]
    assert "_id" not in str(ranked) and "另一门课" not in str(ranked)
    assert call("materials", course="数字通信", query=FIND, ranked=True)["status"] == "not_found"


def test_literal_page_to_new_guide_and_live_revocation(room, client):
    first, scope = seed(room)
    path = "/api/agent/conversations/" + client.post("/api/agent/conversations", json={}).json()["id"]
    msg = local(client, FIND, path=path)
    result = msg["data"]["study_pages"][0]
    assert result["course_id"] == room["cid"] and result["quote"] == LESSON and "digest" not in result
    with sessions() as db:
        raw = db.scalar(select(messages.c.data).where(messages.c.id == msg["id"]))
        assert "digest" in str(raw) and LESSON not in str(raw)
    hint = dict(page_run=msg["run_id"], page_index=0, page_action="quiz")
    body = dict(id=uid(), engine="qwenpaw", capability="chat", text="按这页出题", config=dict(auto_route=True, study=hint))
    alien = "/api/agent/conversations/" + client.post("/api/agent/conversations", json={}).json()["id"]
    assert client.post(alien + "/turns", json=body).status_code == 409
    assert client.post(path + "/turns", json={**body, "config": dict(auto_route=True,
        study={**hint, "quote": "篡改"})}).status_code == 422
    key, lease, _ = start(client, "按这一页考我一道", path.rsplit("/",1)[-1], config=body["config"])
    row, _ = agent_store.load_execution(key, lease)
    chosen = row["payload"]["guide_step"]
    assert chosen["skill"] == "quiz" and chosen["source"]["page"] == result["page"]
    assert "auto_file_ids" not in row["payload"]
    agent_store.finish(key, lease, "cancelled")
    with sessions.begin() as db:
        db.execute(update(Asset).where(Asset.id == result["asset_id"]).values(course_id=room["other"]))
        assert read_page(db, room["owner"], chosen["source"]) is None
    reloaded = next(m for m in client.get(path).json()["messages"] if m["id"] == msg["id"])
    assert reloaded["data"]["study_pages"] == [{"unavailable": True}]
    assert client.post(path + "/turns", json=body).status_code == 409


def test_live_preview_can_reconnect_never_shows_body_or_answer(room, client):
    seed(room)
    run, _, _, path = begin(client, room, text=GOAL, dispatched=False)
    key, lease = run["id"], run["lease"]
    row, ref = agent_store.load_execution(key, lease)
    prompt = agent_worker.prompt_for(row, ref)
    assert LESSON in prompt and SCOPE in prompt
    assert "另一门课" not in prompt and "隐私" not in prompt
    agent_store.persist(key, lease, "status", {"phase": "submitting"}, dispatched=True, payload=row["payload"])
    agent_store.persist(key, lease, "study_start", {"pages": [{"name": "伪造预览"}]})
    url = f"/api/agent/runs/{key}/events?after=50000000"
    def stream(endpoint):
        return [json.loads(line) for line in client.get(endpoint).text.splitlines() if line.strip()]
    for endpoint in (url, url.split("?")[0]):
        data = stream(endpoint)
        items = [x["data"]["pages"] for x in data if x["event"] == "study_start"]
        assert len(items) == 1 and [p["role"] for p in items[0]] == ["lesson","scope"]
        assert not any(k in str(items) for k in (LESSON, "digest", "quote", "伪造预览", "answer"))
    agent_store.finish(key, lease, "cancelled")
    assert not any(x["event"] == "study_start" for x in stream(url))


def test_range_notice_cannot_be_the_lesson(room, client):
    seed(room)
    run, call, _, _ = begin(client, room)
    docs = call("materials", query="本次只考")["files"]
    tag = docs[0]["pages"][0]["evidence"]
    assert choose(call, "layers", tag) == "needs_lesson"
    lesson = call("materials", query="均值为常数")["files"][0]["pages"][0]["evidence"]
    assert choose(call, "layers", lesson, scope_evidence=tag) == "chosen"
    agent_store.finish(run["id"], run["lease"], "cancelled")


def test_ordinary_question_uses_real_pages_beyond_first_six_and_rechecks(room, client):
    from learning.study_pages import question_refs
    seed(room)
    text = "通信原理课件里的广义平稳，为什么均值不变还不够？"
    key, lease, path = start(client, text)
    row, session = agent_store.load_execution(key, lease)
    p = row["payload"]
    assert p["page_lookup"] == {"course_id": room["cid"]}
    with sessions() as db:
        refs = p["reference_pages"] = question_refs(db, row)
    assert refs and refs[0]["asset_id"] not in p.get("auto_file_ids", [])
    prompt = agent_worker.prompt_for(row, session)
    assert LESSON in prompt and "另一门课" not in prompt and "隐私" not in prompt
    assert LESSON not in str(p)
    agent_store.persist(key, lease, dispatched=True, payload=p)
    agent_store.finish(key, lease, "completed", "均值以外还要看自相关函数。")
    m = client.get(path).json()["messages"][-1]
    assert "还要看" in m["text"] and m["data"]["reference_pages"][0]["quote"] == LESSON
    assert "digest" not in str(m)
    k, l, _ = start(client, "用原文讲讲这页", path.rsplit("/", 1)[-1])
    followup = agent_store.load_execution(k, l)[0]["payload"]["guide_step"]
    assert followup["source"]["asset_id"] == refs[0]["asset_id"]
    agent_store.finish(k, l, "cancelled")
    with sessions.begin() as db:
        db.execute(delete(Asset).where(Asset.id == refs[0]["asset_id"]))
    old = next(item for item in client.get(path).json()["messages"] if item["id"] == m["id"])
    assert old["data"]["reference_pages"] == [{"unavailable": True}]


def test_named_file_pins_even_when_another_course_has_same_name(room, client):
    from learning.agent_knowledge import automatic_sources
    from learning.study_pages import question_refs
    from learning.workspace import Source
    first, _ = seed(room)
    owner, cid = room["owner"], room["cid"]
    with sessions.begin() as db:
        asset(db, owner, room["other"], "广义平稳原文", "另一科讲义.pdf")
        found, issue, scope = automatic_sources(db, owner, "通信原理的第六讲.pdf 中广义平稳是什么", None)
        assert not issue and len(found) == 1 and scope == dict(course_id=cid, asset_id=first)
        refs = question_refs(db, dict(owner=owner, payload={"page_lookup": scope}, text="第六讲.pdf 讲的广义平稳"))
        assert len(refs) == 1 and refs[0]["page"] == 14
        found, issue, scope = automatic_sources(db, owner, "另一科讲义.pdf 里说的是什么", Source(course_id=cid))
        assert not found and issue and scope is None
        assert automatic_sources(db, owner, "通信原理，不用看课件", None) == ([], None, None)


def test_deleted_or_abandoned_lookup_clears_refresh_flag(room, client):
    from learning.library_schema import waits
    with sessions.begin() as db:
        aid = asset(db, room["owner"], room["cid"], "", "扫描件.pdf")
        library_scan.enqueue(db, aid, [1])
    path = "/api/agent/conversations/" + client.post("/api/agent/conversations", json={}).json()["id"]
    m = local(client, "通信原理里相位偏移在哪一页", path=path)
    assert "page_wait" in m["data"]
    with sessions.begin() as db:
        db.execute(delete(waits).where(waits.c.run_id == m["run_id"]))
        db.execute(delete(Asset).where(Asset.id == aid))
    m = client.get(path).json()["messages"][-1]
    assert "page_wait" not in m["data"] and "重新查找" in m["text"]


def referenced_answer(client, room, *, failure=False):
    from learning.study_pages import question_refs
    first, _ = seed(room)
    chapter = "广义平稳的性质。固定时间差后平移两个时刻，自相关函数不应改变。"
    with sessions.begin() as db:
        db.execute(pages.insert().values(asset_id=first, page=15, body=chapter, folded=chapter))
    key, lease, path = start(client, "老师的通信原理课件里为什么用时间差判定广义平稳？")
    run, _ = agent_store.load_execution(key, lease)
    with sessions() as db:
        refs = run["payload"]["reference_pages"] = question_refs(db, run)
    assert {r["page"] for r in refs} == {14, 15}
    agent_store.persist(key, lease, payload=run["payload"], dispatched=True)
    if failure:
        agent_store.finish(key, lease, "failed", error="上游超时")
    else:
        agent_store.finish(key, lease, "completed", "先固定时间差再平移两点。")
    return path, key


def test_short_followup_limits_agent_to_previous_sources_and_requested_skill(room, client):
    path, _ = referenced_answer(client, room)
    run, call, _, _ = begin(client, room, path=path, text="那考考我", dispatched=False)
    key, lease = run["id"], run["lease"]
    current, ref = agent_store.load_execution(key, lease)
    prompt = agent_worker.prompt_for(current, ref)
    assert "上一条回答参考的原页" in prompt and LESSON in prompt
    payload = current["payload"]
    evidence = payload["guide_pages"]
    assert {r["page"] for r in evidence.values()} == {14, 15}
    tag = next(t for t, r in evidence.items() if r["page"] == 15)
    agent_store.persist(key, lease, payload=payload, dispatched=True)
    assert call("materials", query="信道容量")["files"] == []
    assert choose(call, "layers", tag) == "needs_reference"
    assert choose(call, "quiz", "made-up") == "needs_reference"
    assert choose(call, "quiz", tag) == "chosen"
    step = agent_store.load_execution(key, lease)[0]["payload"]["guide_step"]
    assert step["source"]["page"] == 15 and step["skill"] == "quiz"
    agent_store.finish(key, lease, "cancelled")


def test_model_failure_does_not_discard_pages_or_repeat_the_task(room, client):
    path, old = referenced_answer(client, room, failure=True)
    result = client.get(path).json()["messages"]
    assert len(result) == 2 and result[-1]["data"]["page_fallback"]
    assert len(result[-1]["data"]["reference_pages"]) == 2 and "没能完成" in result[-1]["text"]
    assert client.get("/api/agent/runs/" + old).json()["state"] == "failed"
    key, lease, _ = start(client, "按第15页考我", path.rsplit("/", 1)[-1])
    p = agent_store.load_execution(key, lease)[0]["payload"]
    assert p["guide_step"]["source"]["page"] == 15 and p["guide_step"]["skill"] == "quiz"
    agent_store.finish(key, lease, "cancelled")


@pytest.mark.parametrize("text", ["就考考我数电", "别出题", "那考考我两道", "你能不能出题", "帮忙翻译：那考考我"])
def test_subject_change_and_discussion_do_not_inherit_a_page(text):
    from learning.study_pages import _short_action
    assert _short_action(text) is None



def test_anonymous_problem_finds_only_authorized_unassigned_pages(room, monkeypatch):
    from learning import study_evidence as ev
    line = "离负载三分之一波长的那道题，是波峰还是波谷？帮我找一下"
    sentence = "例题 传输线负载匹配。距负载λ/3的位置出现电压波节，计算阻抗。"
    owner = room["owner"]
    with sessions.begin() as db:
        key = asset(db, owner, None, sentence, "9 上.pdf")
        hidden = asset(db, owner, None, sentence + "秘密", "临时.pdf")
        db.execute(update(Asset).where(Asset.id == hidden).values(internal_snapshot=True))
    assert ev.exercise_request(line) and not ev.exercise_request("别帮我找题，翻译这句话。")
    assert "λ/3" in ev.terms_of(line)
    monkeypatch.setattr(ev, "focus", lambda *_: None)
    def match(origin, who, _, facts, schema):
        assert who == owner and len(facts["候选"]) == 1 and "秘密" not in str(facts)
        return schema(index=1, quote="出现电压波节", answer="电压波节，即电压最小值。")
    monkeypatch.setattr(ev, "generate", match)
    run = {"payload": {}, "text": line, "owner": owner}
    actor = SimpleNamespace(owner=owner)
    with sessions() as db:
        assert not ev.ranked(db,uid(),line)
        assert not ev.ranked(db,owner,line,course=room["cid"])
        reply = ev.locate(db,run,"local")
        text, data = ev.publish(db,actor,reply)
        assert text.startswith("电压波节") and data["study_pages"][0]["asset_id"] == key
        assert read_page(db,owner,data["study_pages"][0]) and not read_page(db,uid(),data["study_pages"][0])
        monkeypatch.setattr(ev,"generate",lambda *_:ev.Hit(index=1,quote="没有这句话",answer="假定的回答"))
        assert "假定" not in ev.locate(db,run,"local")[0]
        db.execute(update(Asset).where(Asset.id == key).values(course_id=room["other"]))
        assert ev.publish(db,actor,reply)[1] == {}
