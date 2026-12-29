"""A goal enters through real chat HTTP. Only generation and native I/O are replaced."""
import asyncio
from datetime import datetime
import json
import time
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select, update

from learning import agent_store, agent_worker, practice, study_execution, study_guide, study_review
from learning.agent_schema import events, runs
from learning.auth import digest
from learning.classroom_schema import courses
from learning.db import Asset, Binding, sessions
from learning.library_index import REVISION
from learning.library_schema import documents, pages
from learning.study_suggestions import Plan
from learning.workspace_schema import activities, guides
from test_continuity import case, uid, store  # noqa: F401
from test_practice_chat import student, ITEMS, start  # noqa: F401

GOAL = "我下周三考通信原理，这学期基本没听，你帮我准备一下。"
SOURCE = "第 5 章 二元对称信道。当 p=1 时，每个比特都会翻转，可以逐位取反恢复。"
FOCUS = "区分确定翻转和随机翻转"
QUIZ = practice.validate_quiz(dict(question="p=1 时如何恢复输入？",
    options=["逐位取反", "不能恢复", "输出不变", "随机猜测"], correct=0, explanation="取反恢复原始比特。"))
LESSON = dict(intuition="给答案取反", principle="这是可逆映射", transfer="把每个灯泡的亮灭状态反过来")


def asset(db, owner, cid, body, name="第5章 信道容量.pdf"):
    key = uid()
    db.add(Asset(id=key, owner=owner, course_id=cid, name=name, size=1543))
    db.flush()
    db.execute(documents.insert().values(asset_id=key, revision=REVISION,
        state="ready" if body else "empty", attempts=1, after=0))
    if body:
        db.execute(pages.insert().values(asset_id=key, page=2, body=body, folded=body.casefold()))
    return key


@pytest.fixture
def room(case):
    owner, cid, now = case
    ticket = uid()
    with sessions.begin() as db:
        db.get(Binding, owner).tool_digest = digest(ticket)
        term = db.scalar(select(courses.c.term_id).where(courses.c.id == cid))
        other = uid()
        db.execute(courses.insert().values(id=other, owner=owner, name="数字通信", term_id=term))
        source = asset(db, owner, cid, SOURCE)
        asset(db, owner, other, "别的课程秘密")
        asset(db, owner, cid, "", "00 考前重点（扫描）.pdf")
        asset(db, owner, cid, "考信道容量，不考调制。", "答疑记录.txt")
    return dict(owner=owner, cid=cid, now=now, ticket=ticket, source=source, other=other)


def begin(client, room, text=GOAL, path=None, action=None, anchor=None, dispatched=True, target=None):
    config = {"auto_route": True}
    if action:
        config["study"] = dict(guide_action=action, guide_run=anchor)
        if target:
            config["study"]["guide_asset"] = target
    key, lease, path = start(client, text, path.rsplit("/", 1)[-1] if path else None, config=config)
    if dispatched:
        agent_store.persist(key, lease, dispatched=True)
    run, ref = agent_store.load_execution(key, lease)
    def call(where, session=None, status=200, **fields):
        info = dict(user_id=room["owner"], session_id=ref["session_id"], channel="console")
        r = client.post("/internal/runtime/study/" + where,
                        headers={"Authorization": "Bearer " + room["ticket"]},
                        json={"session": {**info, **(session or {})}, **fields})
        assert r.status_code == status, r.text[:200]
        return r.json()
    def finish(product=QUIZ, text="先试一题。", state="completed"):
        generated = {"guide_product": product, "origin": ref["origin"]} if product else {}
        agent_store.finish(key, lease, state, text, guided=generated)
        return client.get(path).json()["messages"][-1]
    return run, call, finish, path


def choose(call, skill="quiz", evidence=None, **fields):
    if evidence is None:
        data = call("materials", query="二元对称")
        evidence = data["files"][0]["pages"][0]["evidence"]
    return call("step", skill=skill, focus=FOCUS, evidence=evidence, **fields)["status"]


def local(client, text, path=None, **hint):
    config = dict(auto_route=True, study=hint) if hint else dict(auto_route=True)
    key, lease, path = start(client, text, path.rsplit("/", 1)[-1] if path else None, config=config)
    run, _ = agent_store.load_execution(key, lease)
    assert "study_action" in run["payload"]
    asyncio.run(agent_worker.execute(key, lease))
    return client.get(path).json()["messages"][-1]


def test_short_page_reference_round_trip_from_an_ordinary_conversation(room, client):
    run, call, finish, _ = begin(client, room, text="查一下这学期通信原理讲到哪儿了")
    assert not run["payload"].get("guide_request")
    picked = call("materials", course="通信原理", query="二元对称")["files"][0]["material"]
    data = call("materials", material=picked, page=2)
    assert data["files"][0]["pages"] == [dict(page=2, excerpt=SOURCE, start=1)]
    assert "别的课程秘密" not in str(data) and "_id" not in str(data)
    rejected = call("materials", course="数字通信", material=picked, page=2)
    assert rejected == {"subject":room["owner"], "status":"no_match"}
    with sessions() as db:
        other = db.scalar(select(Asset.id).where(Asset.owner==room["owner"],Asset.course_id==room["other"]))
    foreign = other.replace("-","")[:12]
    assert call("materials",material=foreign,page=2) == rejected
    assert call("materials",course="数字通信",material=foreign,page=2) == rejected
    call("materials", session={"session_id": "other"}, material=picked, page=2, status=403)
    with sessions.begin() as db:
        key = room["source"][:13] + uid()[13:]
        db.add(Asset(id=key, owner=room["owner"], course_id=room["other"], name="另一份.pdf", size=10))
    assert call("materials", material=picked, page=2, offset=1)["status"] == "ambiguous_file"
    specific = call("materials", course="通信原理", material=picked, page=2)
    assert specific["files"][0]["pages"][0]["excerpt"] == SOURCE
    # A late native read must still be scoped after the active run has ended.
    finish(product=None)
    assert call("materials",material=foreign,page=2) == rejected


@pytest.fixture
def no_native_children(room):
    """Run the native child lookup on loopback. A random DNS name can outlast the test client."""
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from threading import Thread

    class Registry(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path != "/api/chats":
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b"[]")

    with HTTPServer(("127.0.0.1", 0), Registry) as server:
        with sessions.begin() as db:
            db.get(Binding, room["owner"]).qwenpaw = f"http://127.0.0.1:{server.server_port}"
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            yield
        finally:
            server.shutdown()
            thread.join()


def test_native_page_evidence_and_history_boundary(room, client, no_native_children):
    owner, cid, now = room["owner"], room["cid"], room["now"]
    with sessions.begin() as db:
        store(db, owner, cid, now-500, correct=False)
        store(db, owner, cid, now-300, correct=False, reflection={"revision": 1, "kind": "disputed"},
              product=dict(QUIZ, question="有争议的题目"))
    run, call, finish, path = begin(client, room)
    assert run["payload"]["guide_request"] == dict(mode="begin", course_id=cid)
    call("materials", session={"session_id": "wrong"}, status=403)
    call("materials", session={"user_id": "unknown"}, status=403)
    call("materials", session={"channel": "cron"}, status=403)
    listed = call("materials", course="通信原")
    assert listed["files"][0]["state"] == "empty" and len(listed["files"]) == 3
    assert "别的课程" not in str(listed) and "_id" not in str(listed)
    assert call("materials", course="数字通信")["status"] == "not_found"
    readable = call("materials", material="第5章 信道容量.pdf", page=2)["files"][0]
    page = readable["pages"][0]
    assert page["excerpt"] == SOURCE and page["page"] == 2
    assert call("materials", material=readable["material"], page=3)["files"][0]["page_missing"]
    assert call("materials", query="XYZ")["status"] == "no_match"
    assert call("materials", page=1)["status"] == "material_required"
    history = call("history")
    assert len(history["recent"]) == 1 and history["recent"][0]["result"] == "选错"
    assert all(s not in str(history) for s in ("有争议的题目", "私有理由", "不要在推荐", "explanation"))
    assert choose(call, evidence="invented") == "missing_source"
    assert choose(call, evidence=page["evidence"]) == "chosen"
    assert choose(call, "contrast", page["evidence"]) == "already_chosen"
    m = finish(text="先按错题复习。正确答案是 A。")
    assert "答案" not in m["text"] and m["data"]["study_guide"]["step"] == 1
    a = m["data"]["activities"][0]
    assert a["kind"] == "quiz" and a["source"]["asset_id"] == room["source"]
    assert set(a["product"]) == {"question", "options", "version", "option_ids"}
    assert choose(call, evidence=page["evidence"]) == "not_requested"
    with sessions() as db:
        assert "guide_pages" not in db.scalar(select(runs.c.payload).where(runs.c.id == run["id"]))
    _, next_call, _, _ = begin(client, room)
    assert choose(next_call, evidence=page["evidence"]) == "missing_source"


@pytest.mark.parametrize("text", [
    "如果我说“带我复习通信原理”会发生什么？", "我想复习，先不要开始", "帮我复习通信原理，只要计划",
    "考试范围是什么？", "我想复习，别出题", "翻译一下：考试快到了，救我", "帮我复习通信原理，可以吗",
    "以下是材料：下周三考试，帮我准备一下", "不要帮我备考，今天只讨论计划",
])
def test_conversation_and_refusal_do_not_start_learning(text):
    assert not study_guide.requested(text)


def test_original_date_survives_crossing_sunday():
    zone = ZoneInfo("Asia/Shanghai")
    sunday = datetime(2026, 12, 13, 23, 59, tzinfo=zone)
    end = study_guide.end_time(GOAL, int(sunday.timestamp()), str(zone))
    assert datetime.fromtimestamp(end, zone) == datetime(2026, 12, 17, tzinfo=zone)


def test_next_day_resume_draft_then_change_direction_and_close(room, client, monkeypatch):
    owner, now = room["owner"], room["now"]
    run, call, finish, path = begin(client, room)
    assert choose(call) == "chosen"
    first = finish()["data"]
    guide = first["study_guide"]
    a = first["activities"][0]
    with sessions() as db:
        manual = Plan(db, owner, now+1, manual=True).view()["item"]
        assert manual["kind"] == "guide" and manual["title"] == "接着上次复习"
        assert Plan(db, owner, now+1).view()["item"] is None
        assert study_guide.live_rows(db, owner, guide["expires"]-1)
        assert not study_guide.live_rows(db, owner, guide["expires"])
    url = ITEMS + "/" + a["id"]
    draft = client.post(url+"/draft", json=dict(choice=1, revision=0, reason="我的未交草稿")).json()["draft"]
    reopened = local(client, "接着上次复习")
    assert reopened["data"]["activities"][0]["draft"] == draft
    assert reopened["data"]["study_guide"]["anchor"] == run["id"]
    assert not reopened["data"]["activities"][0]["answer"]
    answered = client.post(url + "/answer", json=dict(choice=1, revision=1, reason="我以为不能恢复")).json()
    assert not answered["answer"]["correct"]
    second, other, done, other_path = begin(client, room, "按我的作答继续")
    req = second["payload"]["guide_request"]
    assert req["root"] == req["previous"] == run["id"]
    with sessions() as db:
        prompt = study_execution.guidance(db, second, now+86400)
        expected_day = datetime.fromtimestamp(guide["expires"]-1, ZoneInfo("Asia/Shanghai")).date().isoformat()
        assert json.loads(prompt.split("\n")[-1])["考试日期（按提出目标当天计算）"] == expected_day
        assert GOAL in prompt and "选错" in prompt and "我以为不能恢复" in prompt and "我的未交草稿" not in prompt
    assert choose(other, "layers") == "chosen"
    response = done(LESSON)
    assert response["data"]["study_guide"]["step"] == 2
    assert client.get(path).json()["messages"][-1]["data"]["study_guide"]["status"] == "advanced"
    assert "进度变了" in local(client, "继续", guide_action="next", guide_run=run["id"])["text"]
    closed = local(client, "结束", other_path, guide_action="close", guide_run=second["id"])
    assert "结束" in closed["text"]
    assert client.get(other_path).json()["messages"][-3]["data"]["study_guide"]["status"] == "closed"
    assert client.get(url).json()["answer"] == answered["answer"]
    with sessions() as db:
        assert not study_guide.live_rows(db, owner, now+3)


def test_old_result_cannot_replace_new_answer_or_create_second_step(room, client):
    run, call, finish, path = begin(client, room)
    assert choose(call) == "chosen"
    aid = finish()["data"]["activities"][0]["id"]
    args = dict(text="先讲讲", action="explain", anchor=run["id"])
    late, other, done, _ = begin(client, room, **args)
    assert choose(other) == "needs_explanation"
    assert choose(other, "layers") == "chosen"
    client.post(ITEMS+"/"+aid+"/answer", json=dict(choice=0)).raise_for_status()
    assert "进度变了" in done(LESSON)["text"]
    first, a, save, _ = begin(client, room, **args)
    second, b, stale, _ = begin(client, room, **args)
    assert choose(a, "layers") == choose(b, "layers") == "chosen"
    assert save(LESSON)["data"]["study_guide"]["step"] == 2
    assert "进度变了" in stale(LESSON)["text"]
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(activities).where(activities.c.owner == room["owner"])) == 2
        assert db.scalar(select(guides.c.current_run).where(guides.c.root == run["id"])) == first["id"]


@pytest.mark.parametrize("change", ["moved", "text", "archived", "cancelled", "assessment", "switch"])
def test_revalidate_when_committing(room, client, change):
    run, call, finish, path = begin(client, room)
    assert choose(call) == "chosen"
    with sessions.begin() as db:
        if change == "moved":
            db.get(Asset, room["source"]).course_id = room["other"]
        if change == "text":
            db.execute(update(pages).where(pages.c.asset_id == room["source"]).values(body="已经改成别的原文。"))
        if change == "archived":
            from learning.agent_schema import conversations
            db.execute(update(conversations).where(conversations.c.id == run["conversation_id"]).values(archived=True))
        if change == "cancelled":
            db.execute(update(runs).where(runs.c.id == run["id"]).values(cancel_requested=True))
        if change == "assessment":
            from learning.assessment_scope import assessments
            db.execute(assessments.insert().values(owner=room["owner"], id=uid(), declaration="独立考试"))
        if change == "switch":
            db.get(Binding, room["owner"]).qwenpaw = "http://changed-" + uid()
    if change == "assessment":
        call("materials", status=409)
    finish()
    with sessions() as db:
        assert db.scalar(select(activities.c.id).where(activities.c.owner == room["owner"])) is None
        assert db.scalar(select(guides.c.root).where(guides.c.owner == room["owner"])) is None
        if change == "cancelled":
            assert db.scalar(select(runs.c.state).where(runs.c.id == run["id"])) == "cancelled"


def test_failed_review_has_private_exact_retry(room, client, monkeypatch, student):
    run, call, finish, path = begin(client, room, GOAL+"先摸摸我的底。")
    assert choose(call, "layers") == "needs_test"
    assert choose(call) == "chosen"
    result = finish(None)
    assert result["data"]["guide_retry"] == run["id"]
    assert result["data"]["study_source"]["page"] == 2
    assert "activities" not in result["data"]
    student(1)
    assert "进度变了" in local(client, "继续", guide_action="retry", guide_run=run["id"])["text"]
    student(0)
    monkeypatch.setattr(study_execution, "generate_for_chat", lambda row: QUIZ)
    monkeypatch.setattr(study_review, "inspect", lambda *args: QUIZ)
    key, lease, _ = start(client, "只重试这一步", run["conversation_id"], config=dict(
        auto_route=True, study=dict(guide_action="retry", guide_run=run["id"])))
    asyncio.run(agent_worker.execute(key, lease))
    items = client.get(path).json()["messages"]
    assert "guide_retry" not in items[-3]["data"] and items[-3]["data"]["study_resumed"] == key
    assert items[-1]["data"]["study_guide"]["root"] == run["id"]
    assert items[-1]["data"]["activities"][0]["source"]["page"] == 2
    assert "进度变了" in local(client, "重试", path, guide_action="retry", guide_run=run["id"])["text"]


def test_worker_selects_one_step_from_native_tools_without_leaking_candidates(room, client, monkeypatch):
    from learning import agent_recall
    from learning.agent_native import QwenPaw
    run, call, _, path = begin(client, room, dispatched=False)
    generated = []

    async def empty(*args, **kw):
        return None

    async def stream(self, row, prompt, reconnect):
        assert GOAL in prompt and "learning_study_step" in prompt
        yield {"kind": "admitted", "data": {"session_id": self.ref["session_id"]}}
        yield {"kind": "answer", "data": {"text": "这是尚未核对的草稿，不能显示"}}
        docs = call("materials")["files"]
        scope = next(d["pages"][0] for d in docs if d["name"] == "答疑记录.txt")
        main = next(d["pages"][0] for d in docs if d["name"].startswith("第5章"))
        assert choose(call, "layers", main["evidence"], scope_evidence=scope["evidence"],
                      why="先看考查范围内的信道问题。") == "chosen"
        yield {"kind": "tool", "data": {"name": "learning_study_step", "state": "success",
                                          "output": "学生的私有资料"}}
        yield {"kind": "terminal", "data": {"state": "completed", "answer": "错误讲解不会出现在正文。"}}

    def produce(row):
        generated.append(row["payload"]["source_info"]["quote"])
        return LESSON

    monkeypatch.setattr(QwenPaw, "stream", stream)
    monkeypatch.setattr(QwenPaw, "detail", empty)
    monkeypatch.setattr(agent_recall, "recall", empty)
    monkeypatch.setattr(agent_recall, "synchronize", empty)
    monkeypatch.setattr(study_execution, "generate_for_chat", produce)
    monkeypatch.setattr(study_review, "inspect", lambda *args: LESSON)
    asyncio.run(agent_worker.execute(run["id"], run["lease"]))
    m = client.get(path).json()["messages"][-1]
    assert m["text"] == "先看考查范围内的信道问题。"
    assert m["data"]["activities"][0]["product"] == LESSON
    support = m["data"]["study_guide"]["support"]
    assert support["name"] == "答疑记录.txt" and "quote" not in support
    assert generated == [SOURCE]
    with sessions.begin() as db:
        sent = str(list(db.scalars(select(events.c.data).where(events.c.run_id == run["id"]))))
        assert all(s not in sent for s in ("私有资料", "草稿", "错误讲解", SOURCE))
        assert "checking_study" in sent
        db.get(Asset, support["asset_id"]).course_id = room["other"]
    assert "support" not in client.get(path).json()["messages"][-1]["data"]["study_guide"]


def test_short_reply_is_local_to_card_and_never_hijacks_another_chat(room, client):
    run, call, finish, path = begin(client, room)
    assert choose(call, "layers") == "chosen"
    finish(LESSON)
    with sessions() as db:
        for text, mode in [("没看懂","explain"), ("下一步","next"), ("再练一道","test"),
                           ("结束这轮复习","close"), ("懂了，考考我","test")]:
            assert study_guide.followup(db, room["owner"], run["conversation_id"], text) == dict(
                guide_action=mode, guide_run=run["id"])
        for text in ("如果没看懂呢？", "“考考我”", "不要出题", "解释一下下一步"):
            assert study_guide.followup(db, room["owner"], run["conversation_id"], text) is None
        assert study_guide.followup(db, "another", run["conversation_id"], "下一步") is None
    r, other, end, _ = begin(client, room, "考考我", path)
    assert r["payload"]["guide_request"]["mode"] == "test"
    assert choose(other, "quiz") == "chosen"
    quiz = end()["data"]["activities"][0]
    assert local(client, "继续", path)["data"]["activities"][0]["id"] == quiz["id"]
    with sessions() as db:
        assert study_guide.followup(db, room["owner"], uid(), "考考我") is None


def test_guided_review_blind_solution_must_agree_and_revalidate_corrections(monkeypatch):
    seen = []

    def checker(origin, owner, session, prompt, schema, trigger, **kwargs):
        seen.append((session, kwargs.get("session_thinking")))
        assert session.startswith("alan-internal-study-check-")
        assert QUIZ["explanation"] not in prompt and '"correct"' not in prompt
        return schema(unique=True, index=2, explanation="故意选择另一个选项以模拟分歧")

    monkeypatch.setattr(study_review, "generate", checker)
    with pytest.raises(ValueError, match="independent solution"):
        study_review.inspect("local", "me", "quiz", SOURCE, QUIZ)
    assert seen[0][1] is None
    graph = dict(edges=[dict(start="翻转", end="恢复", relation="可逆", why="逐位取反", evidence=SOURCE)],
                 focus="翻转")

    def replace(origin, owner, session, prompt, schema, trigger, **kwargs):
        assert schema is not study_review.Solution
        invalid = dict(edges=[{**graph["edges"][0], "evidence":"没有这句话"}], focus="翻转")
        return schema(verdict="revise", replacement=invalid)

    monkeypatch.setattr(study_review, "generate", replace)
    from fastapi import HTTPException
    with pytest.raises(HTTPException, match="原文"):
        study_review.inspect("local", "me", "graph", SOURCE, graph)


def test_multiple_active_guides_ask_once_and_archive_invalidates_continuation(room, client):
    keys = set()
    for _ in range(2):
        run, call, finish, path = begin(client, room)
        assert choose(call) == "chosen"
        finish()
        keys.add(run["id"])
    choice = local(client, "接着上次复习")
    assert {x["anchor"] for x in choice["data"]["guide_options"]} == keys
    client.patch(path, json={"archived":True}).raise_for_status()
    resumed = local(client, "接着上次复习")
    assert resumed["data"]["study_guide"]["anchor"] in (keys - {run["id"]})
    assert "进度变了" in local(client, "继续", guide_action="next", guide_run=run["id"])["text"]


def test_unrequested_lookup_cannot_start_an_activity(room, client):
    r, call, _, path = begin(client, room, "帮我复习通信原理，只给我一个计划，不要出题。")
    assert "guide_request" not in r["payload"]
    listed = call("materials", course="通信原理")
    assert listed["status"] == "ok" and "evidence" not in str(listed)
    assert choose(call, evidence="invented") == "not_requested"


def test_explicit_graph_keeps_original_page_and_exercises_get_exact_edge_status(room, client):
    first, call, finish, path = begin(client, room)
    assert choose(call, "contrast") == "chosen"
    finish(dict(left="发送", right="接收", differences=[dict(aspect="方向", left="出", right="进")],
                takeaway="看方向"))
    graph_run, _, _, _ = begin(client, room, "把刚才的内容画成知识图谱", path)
    key = graph_run["id"]
    payload = graph_run["payload"]
    assert payload["source"]["asset_id"] == room["source"]
    assert payload["source"]["page"] == 2 and payload["guide_link"]["previous"] == first["id"]
    edges = [dict(start="信道", end="翻转", relation="可能发生", evidence=SOURCE),
             dict(start="翻转", end="恢复", relation="可以取反", evidence=SOURCE)]
    payload.update(study_product=dict(edges=edges, focus="信道"),
                   source_info=dict(payload["source"], name="第5章 信道容量.pdf", course="通信原理"))
    agent_store.persist(key, graph_run["lease"], payload=payload)
    agent_store.finish(key, graph_run["lease"], "completed")
    m = client.get(path).json()["messages"][-1]
    assert m["data"]["study_guide"]["step"] == 2
    a = m["data"]["activities"][0]
    aid = a["id"]
    assert "edge_progress" not in a
    owner, cid, now = room["owner"], room["cid"], room["now"]
    def latest():
        return client.get(ITEMS+"/"+aid).json()
    with sessions.begin() as db:
        # A separate question on the same page is not a graph relationship.
        store(db, owner, cid, now-350, source=a["source"], correct=False)
    assert "edge_progress" not in latest()
    link = dict(a["source"], activity_id=aid, edge_index=1)
    with sessions.begin() as db:
        store(db, owner, cid, now-300, source=link, correct=False)
        store(db, owner, cid, now-200, source=dict(link, edge_index=0), correct=True)
    progress = latest()["edge_progress"]
    assert progress == dict(labels={"1":"上次答错", "0":"上次答对"}, suggested=1)
    assert "私有理由" not in str(latest())
    assert client.get(path).json()["messages"][-1]["data"]["activities"][0]["edge_progress"] == progress
    question, _, _, _ = begin(client, room, "就图里上次答错的关系考我一道单选题", path)
    assert question["payload"]["practice"]["edge_index"] == 1
    assert question["payload"]["guide_link"]["previous"] == key
    agent_store.finish(question["id"], question["lease"], "cancelled")
    with sessions.begin() as db:
        store(db, owner, cid, now-150, source=link, correct=True, reflection=dict(kind="guess", revision=1))
    assert latest()["edge_progress"]["labels"]["1"] == "上次是猜的"
    with sessions.begin() as db:
        store(db, owner, cid, now-100, source=link, correct=True)
    assert latest()["edge_progress"] == dict(labels={"1":"上次答对", "0":"上次答对"})
    with sessions.begin() as db:
        store(db, owner, cid, now-90, source=link, correct=False, reflection=dict(kind="disputed", revision=1))
    assert latest()["edge_progress"] == dict(labels={"0":"上次答对"})
    with sessions.begin() as db:
        from learning.assessment_scope import assessments
        db.execute(assessments.insert().values(owner=owner, id=uid(), declaration="独立考试"))
    assert "edge_progress" not in latest()


@pytest.mark.parametrize("legacy", [False, True])
def test_resume_a_wrong_graph_answer_stays_with_the_question(room, client, monkeypatch, legacy):
    from test_practice_protocol import final
    _, call, finish, path = begin(client, room)
    assert choose(call, "graph") == "chosen"
    edge = dict(start="确定翻转", relation="可以", end="逐位取反恢复", evidence=SOURCE)
    graph = finish(dict(focus=edge["start"], edges=[edge]))["data"]["activities"][0]
    # A text follow-up without a selected index still uses native question generation.
    config = dict(auto_route=True, study=dict(activity_id=graph["id"]))
    key, lease, _ = start(client, "就这条关系考我一道单选题", path.rsplit("/", 1)[-1], config=config)
    row, _ = agent_store.load_execution(key, lease)
    payload = row["payload"]
    link = payload["guide_link"]
    assert link["step"]["source"]["page"] == 2
    assert link["step"]["focus"] == "确定翻转 → 可以 → 逐位取反恢复"
    if legacy:
        link.pop("step")
    payload.update(source_info={**payload["source"], "course": "通信原理", "name": "第5章 信道容量.pdf"})
    agent_store.persist(key, lease, payload=payload, dispatched=True)
    agent_store.persist(key, lease, "study_candidate", practice.candidate(final()), native_seq=5)
    agent_store.finish(key, lease, "completed")
    question = client.get(path).json()["messages"][-1]["data"]["activities"][0]
    assert question["source"]["edge_index"] == 0
    graded = client.post(ITEMS + "/" + question["id"] + "/answer", json=dict(choice=0)).json()
    assert not graded["answer"]["correct"]
    attempt, select_step, save, _ = begin(client, room, "按我的作答继续", path, "next", key, dispatched=False)
    request = attempt["payload"]["guide_request"]
    assert request["answer_ref"]["asset_id"] == room["source"]
    with sessions() as db:
        prompt = study_execution.guidance(db, attempt, room["now"])
    assert "PRIVATE_SOLUTION" not in prompt
    facts = json.loads(prompt.split("\n")[-1])
    assert facts["接续依据"]["上次所选"] == "0"
    assert len(facts["本轮实时资料"]["files"]) == 1
    page = facts["本轮实时资料"]["files"][0]["pages"][0]
    assert page["page"] == 2 and page["excerpt"] == SOURCE
    agent_store.persist(attempt["id"], attempt["lease"], dispatched=True, payload=attempt["payload"])
    other = select_step("materials", query="不考调制")["files"][0]["pages"][0]["evidence"]
    assert choose(select_step, "layers", evidence=other) == "needs_reference"
    assert choose(select_step, "layers", evidence=page["evidence"]) == "chosen"
    fresh, ref = agent_store.load_execution(attempt["id"], attempt["lease"])

    def generate(run):
        assert run["review_attempt"]["已选项"] == "0"
        assert "PRIVATE_SOLUTION" not in str(run["review_attempt"])
        assert run["payload"]["source_info"]["quote"] == SOURCE
        return LESSON

    monkeypatch.setattr(study_execution, "generate_for_chat", generate)
    monkeypatch.setattr(study_review, "inspect", lambda *args, **kwargs: LESSON)
    result = study_execution.prepare_product(fresh, ref["origin"], lambda: True)
    assert result["guide_product"] == LESSON
    assert save(LESSON)["data"]["activities"][0]["source"]["page"] == 2


def test_one_graph_tap_uses_checked_quiz_and_keeps_the_exact_edge(room, client, monkeypatch):
    _, call, finish, path = begin(client, room)
    assert choose(call, "graph") == "chosen"
    edges = [dict(start="信道", relation="可能发生", end="翻转", evidence=SOURCE),
             dict(start="确定翻转", relation="可以", end="逐位取反恢复", evidence=SOURCE)]
    graph = finish(dict(focus="确定翻转", edges=edges))["data"]["activities"][0]
    link = dict(activity_id=graph["id"], edge_index=1)
    key, lease, _ = start(client, "就这条关系考我一道单选题", path.rsplit("/", 1)[-1],
                          config=dict(auto_route=True, study=link))
    row, ref = agent_store.load_execution(key, lease)
    p = row["payload"]
    assert "practice" not in p and p["guide_request"]["edge"] == link
    assert p["guide_step"]["skill"] == "quiz"
    assert row["engine"] == "qwenpaw" and row["capability"] == "chat"
    assert study_execution.quiz_relation(None, p["guide_step"], link) is None

    def generate(run):
        assert run["graph_relation"] == "确定翻转 → 可以 → 逐位取反恢复"
        assert "四个选项" not in run["payload"]["skill_request"]
        return practice.validate_quiz({**QUIZ, "options": QUIZ["options"][:3]})

    def checker(origin, owner, session, prompt, schema, trigger, **kwargs):
        assert "确定翻转 → 可以 → 逐位取反恢复" in prompt and QUIZ["explanation"] not in prompt
        assert '"correct"' not in prompt
        return schema(premises="成立", focused=True, options="清楚", unique=True, index=0,
                      outcomes=["逐位取反", "不能恢复", "输出不变"], explanation="逐位取反即可恢复。")

    monkeypatch.setattr(study_execution, "generate_for_chat", generate)
    monkeypatch.setattr(study_review, "generate", checker)
    product = study_execution.prepare_product(row, ref["origin"], lambda: True)
    agent_store.finish(key, lease, "completed", guided=product)
    data = client.get(path).json()["messages"][-1]["data"]
    assert data["study_guide"]["step"] == 2
    q = data["activities"][0]
    assert q["source"]["edge_index"] == 1 and q["source"]["activity_id"] == graph["id"]
    assert len(q["product"]["options"]) == 3 and "outcomes" not in q["product"]
    assert "correct" not in q["product"] and "explanation" not in q["product"]
    client.post(ITEMS + "/" + q["id"] + "/answer", json=dict(choice=1)).raise_for_status()
    assert client.get(ITEMS + "/" + graph["id"]).json()["edge_progress"]["labels"] == {"1": "上次答错"}
    nxt, _, _, _ = begin(client, room, "按我的作答继续", path, "next", key)
    assert nxt["payload"]["guide_request"]["answer_ref"] == p["guide_step"]["source"]


@pytest.mark.parametrize("premises,focused,options", [
    ("矛盾", True, "清楚"), ("信息不足", True, "清楚"), ("成立", False, "清楚"),
    ("成立", True, "结论偏弱"), ("成立", True, "含义重复"), ("成立", True, "有歧义")])
def test_matching_quiz_key_cannot_override_impossible_premises_or_an_unrelated_question(
        monkeypatch, premises, focused, options):
    def checker(origin, owner, session, prompt, schema, trigger, **kwargs):
        assert "所有条件能否同时成立" in prompt and "学生指定的图谱关系" in prompt
        return schema(premises=premises, focused=focused, options=options, unique=True, index=0,
                      outcomes=QUIZ["options"], explanation="只看设问能选出来。")

    monkeypatch.setattr(study_review, "generate", checker)
    with pytest.raises(ValueError, match="invalid premises|imprecise choices"):
        study_review.inspect("local", "me", "quiz", SOURCE, QUIZ, relation="确定翻转 → 可以 → 恢复")


@pytest.mark.parametrize("outcomes", [
    ["1", "0", "不确定", "0"], ["Q=1", "Q=0", "不确定", "Q 等于 0.0"],
    ["1", "0", "不确定"], ["1", "0", "不确定", " "],
])
def test_relation_quiz_requires_distinct_outcomes_for_every_choice(monkeypatch, outcomes):
    def checker(origin, owner, session, prompt, schema, trigger, **kwargs):
        return schema(premises="成立", focused=True, options="清楚", unique=True, index=0,
                      outcomes=outcomes, explanation="在上升沿采样。")

    monkeypatch.setattr(study_review, "generate", checker)
    question = dict(question="上升沿采到 1 后 D 变 0，下个上升沿前 Q 是多少？",
                    options=["保持 1", "跟随 D 变为 0", "无法确定", "Q=0，异步写入"],
                    correct=0, explanation="上升沿采样。")
    with pytest.raises(ValueError, match="imprecise choices"):
        study_review.inspect("local", "me", "quiz", "触发器在上升沿采样。", question, relation="触发器 → 采样 → D")


@pytest.mark.parametrize("moved", [False, True])
def test_withheld_graph_quiz_offers_local_recall_without_publishing_a_candidate(room, client, moved):
    _, call, finish, path = begin(client, room)
    assert choose(call, "graph") == "chosen"
    edge = dict(start="确定翻转", relation="可以", end="逐位取反恢复", evidence=SOURCE, why="已确认的解释")
    graph = finish(dict(focus=edge["start"], edges=[edge]))["data"]["activities"][0]
    hint = dict(activity_id=graph["id"], edge_index=0)
    key, lease, _ = start(client, "就这条关系考我一道单选题", path.rsplit("/", 1)[-1],
                          config=dict(auto_route=True, study=hint))
    agent_store.finish(key, lease, "completed", guided={"guide_failure": study_execution.UNCHECKED,
                       "rejected": "不得出现的答案"})
    failed = client.get(path).json()["messages"][-1]
    data = failed["data"]
    assert data["guide_retry"] == key
    assert data["guide_recall"] == {k: edge[k] for k in ("start", "relation", "end")}
    assert "不得出现" not in str(failed) and "guide_recall_ref" not in data and "digest" not in str(failed)
    assert "activities" not in data and "edge_progress" not in client.get(ITEMS + "/" + graph["id"]).json()
    if moved:
        with sessions.begin() as db:
            db.execute(update(pages).where(pages.c.asset_id == room["source"]).values(body="课件已更换。"))
        stored = client.get(path).json()["messages"][-1]["data"]
        assert stored["study_source"] == {"unavailable": True}
        assert "guide_retry" not in stored and "guide_recall" not in stored
        return
    again, _, save, _ = begin(client, room, "只重试刚才这一步", path, "retry", key)
    assert again["payload"]["guide_request"]["edge"] == hint
    q = save()["data"]["activities"][0]
    assert q["source"]["activity_id"] == graph["id"] and q["source"]["edge_index"] == 0
    old = client.get(path).json()["messages"][-3]["data"]
    assert "guide_recall" not in old and "guide_retry" not in old


@pytest.mark.parametrize("flag,pinned", [(None, False), ("guess", True), ("hint", True), ("disputed", False)])
def test_uncertain_answer_stays_on_the_page_but_disputed_question_is_not_a_mistake(room, client, flag, pinned):
    row, call, finish, path = begin(client, room)
    assert choose(call) == "chosen"
    aid = finish()["data"]["activities"][0]["id"]
    client.post(ITEMS + "/" + aid + "/answer", json=dict(choice=int(flag == "disputed"))).raise_for_status()
    if flag:
        with sessions.begin() as db:
            db.execute(update(activities).where(activities.c.id == aid).values(reflection=dict(kind=flag, revision=1)))
    nxt, _, _, _ = begin(client, room, "按我的作答继续", path, "next", row["id"])
    assert ("answer_ref" in nxt["payload"]["guide_request"]) == pinned


def test_nothing_but_question_text_can_inform_graph_priorities(room, client):
    from learning.study_graph import practice_context
    source = dict(asset_id=room["source"], course_id=room["cid"], page=2)
    owner, now = room["owner"], room["now"]
    with sessions.begin() as db:
        store(db, owner, room["cid"], now-90, correct=False, source=source, product=QUIZ)
        store(db, owner, room["cid"], now-100, correct=False, source=dict(source,page=1))
        store(db, owner, room["cid"], now-110, correct=False, source=source, reflection=dict(kind="disputed"))
        assert practice_context(db, owner, source) == [QUIZ["question"]]


def test_retry_invalid_schema_in_a_new_session_but_not_disagreeing_solutions(monkeypatch):
    sessions_used = []
    def check(origin, owner, session, prompt, schema, trigger, **kwargs):
        sessions_used.append(session)
        if len(sessions_used) == 1:
            return schema.model_validate_json("<call name='learning_plan'>")
        return schema(verdict="pass")
    monkeypatch.setattr(study_review, "generate", check)
    assert study_review.inspect("local", "demo", "layers", SOURCE, LESSON) == LESSON
    assert len(set(sessions_used)) == 2


@pytest.mark.parametrize("has_file", [False, True])
def test_general_foundation_requires_entire_course_unreadable_then_switches_to_original(room, client, has_file):
    with sessions.begin() as db:
        db.execute(update(Asset).where(Asset.course_id == room["cid"]).values(course_id=room["other"]))
        if has_file:
            asset(db, room["owner"], room["cid"], "")
    r, call, done, path = begin(client, room)
    result = call("materials")
    assert result["inventory"] == dict(files=int(has_file), readable=0)
    assert result["status"] == ("unreadable" if has_file else "empty_library")
    assert choose(call, "layers", result["topic"]["evidence"]) == "chosen"
    m = done(LESSON)
    assert "通用基础" in m["text"] and "考试范围还没确认" in m["text"]
    assert m["data"]["study_guide"]["basis"] == "general"
    assert "asset_id" not in m["data"]["activities"][0]["source"]
    with sessions.begin() as db:
        key = asset(db, room["owner"], room["cid"], SOURCE)
    second, lookup, finish, _ = begin(client, room, "下一步", path)
    assert "topic" not in lookup("materials", query="不存在的词")
    assert choose(lookup) == "chosen"
    final = finish()
    assert final["data"]["study_guide"]["step"] == 2
    assert "basis" not in final["data"]["study_guide"]
    assert final["data"]["activities"][0]["source"]["asset_id"] == key


def test_source_only_and_unsuccessful_search_never_mean_empty_library(room, client):
    r, call, end, _ = begin(client, room)
    result = call("materials", query="错误关键词")
    assert result["inventory"]["readable"] == 2 and "topic" not in result
    end(state="cancelled")
    with sessions.begin() as db:
        db.execute(update(Asset).where(Asset.course_id == room["cid"]).values(course_id=room["other"]))
    strict, check, _, _ = begin(client, room, GOAL+"只按老师的课件来。")
    assert strict["payload"]["guide_request"]["source_only"]
    assert "topic" not in check("materials")
    third, general, _, _ = begin(client, room)
    token = general("materials")["topic"]["evidence"]
    assert choose(check, evidence=token) == "missing_source"
    with sessions.begin() as db:
        asset(db, room["owner"], room["cid"], SOURCE)
    assert choose(general, evidence=token) == "missing_source"


def test_old_graph_read_unifies_numeric_aliases_without_reordering():
    from learning.study_graph import unify_labels
    graph = dict(edges=[dict(start="p 等于 1", end="可恢复", relation="表示", evidence="p 等于 1"),
                        dict(start="p = 1", end="容量为 1", relation="推出", evidence="原文 2")],
                 focus="p 等于 1")
    unify_labels(graph)
    assert [e["start"] for e in graph["edges"]] == ["p = 1"] * 2
    assert [e["evidence"] for e in graph["edges"]] == ["p 等于 1", "原文 2"]
    assert graph["focus"] == "p = 1"


def empty_course_prompt(client, room):
    with sessions.begin() as db:
        db.execute(update(Asset).where(Asset.course_id == room["cid"]).values(course_id=room["other"]))
    k, lease, path = start(client, GOAL + "只按老师的课件来。")
    asyncio.run(agent_worker.execute(k, lease))
    reply = client.get(path).json()["messages"][-1]
    assert reply["data"]["guide_material"]["status"] == "empty"
    assert reply["data"]["guide_material"]["anchor"] == k
    assert "还没有课件" in reply["text"]
    with sessions() as db:
        assert db.scalar(select(runs.c.dispatched).where(runs.c.id == k)) is False
    return path, k


def test_upload_and_continue_is_anchored_not_a_new_goal(room, client):
    path, root = empty_course_prompt(client, room)
    hint = dict(guide_action="material", guide_run=root)
    assert "进度变了" in local(client, "继续", **hint)["text"]  # another conversation
    def reject(code, **extra):
        config = dict(auto_route=True, study={**hint, **extra})
        r = client.post(path+"/turns", json=dict(id=uid(), text="继续", config=config))
        assert r.status_code == code, r.text[:180]
    reject(422, guide_asset="a")
    reject(409, guide_asset=room["source"])  # now assigned to another course
    reject(422, edge_index=0)
    with sessions.begin() as db:
        target = asset(db, room["owner"], room["cid"], SOURCE)
        asset(db, room["owner"], room["cid"], "同名错误版本")
    run, call, finish, _ = begin(client, room, "按课件继续", path, "material", root, target=target)
    req = run["payload"]["guide_request"]
    assert req["original"] == root and req["source_only"] and req["target_asset"] == target
    with sessions() as db:
        prompt = study_execution.guidance(db, run, int(time.time()))
        assert GOAL in prompt and "考试日期" in prompt
    files = call("materials")["files"]
    assert len(files) == 1 and files[0]["pages"][0]["excerpt"] == SOURCE
    assert call("materials", material="其他版本.pdf", page=2)["status"] == "no_match"
    assert call("materials", material=files[0]["material"], page=2)["files"][0]["pages"][0]["excerpt"] == SOURCE
    assert choose(call, "layers", files[0]["pages"][0]["evidence"]) == "chosen"
    reply = finish(LESSON)["data"]
    assert reply["study_guide"]["root"] == root and reply["study_guide"]["step"] == 1
    assert reply["activities"][0]["source"]["asset_id"] == target
    original = client.get(path).json()["messages"][-3]["data"]
    assert original["study_resumed"] == run["id"] and "guide_material" not in original
    assert "进度变了" in local(client, "继续", path, **hint)["text"]


def test_unreadable_upload_does_not_generate_or_lose_request(room, client):
    path, root = empty_course_prompt(client, room)
    with sessions.begin() as db:
        empty = asset(db, room["owner"], room["cid"], "")
    k, lease, _ = start(client, "继续", path.rsplit("/", 1)[-1], config=dict(
        auto_route=True, study=dict(guide_action="material", guide_run=root, guide_asset=empty)))
    asyncio.run(agent_worker.execute(k, lease))
    reply = client.get(path).json()["messages"][-1]
    assert reply["data"]["guide_material"]["status"] == "unreadable"
    assert "activities" not in reply["data"]
    with sessions.begin() as db:
        target = asset(db, room["owner"], room["cid"], SOURCE)
    r, call, finish, _ = begin(client, room, "我已经上传好了，继续", path)
    assert r["payload"]["guide_request"]["original"] == root
    assert "target_asset" not in r["payload"]["guide_request"]
    assert choose(call) == "chosen"
    assert finish()["data"]["activities"][0]["source"]["asset_id"] == target


def test_upload_pending_and_cancel_are_resumable(room, client):
    from learning.study_upload import check_upload
    path, root = empty_course_prompt(client, room)
    with sessions.begin() as db:
        pending = asset(db, room["owner"], room["cid"], "")
        db.execute(update(documents).where(documents.c.asset_id == pending).values(state="indexing"))
    k, lease, _ = start(client, "继续", path.rsplit("/", 1)[-1], config=dict(
        auto_route=True, study=dict(guide_action="material", guide_run=root, guide_asset=pending)))
    run, _ = agent_store.load_execution(k, lease)
    assert asyncio.run(check_upload(run, lease, timeout=0)) == "pending"
    agent_store.finish(k, lease, "completed", guided=dict(file_skipped=True))
    original = client.get(path).json()["messages"][-1]["data"]["guide_material"]
    assert original["status"] == "pending"
    r, _, done, _ = begin(client, room, "继续", path)
    assert r["payload"]["guide_request"]["target_asset"] == pending
    done(state="cancelled")
    messages = client.get(path).json()["messages"]
    assert any(m["data"].get("guide_material") == original for m in messages)

def test_new_material_overrides_an_old_conversation_and_stale_model_answer(room, client):
    with sessions.begin() as db:
        db.execute(update(Asset).where(Asset.course_id == room["cid"]).values(course_id=room["other"]))
    first, call, finish, path = begin(client, room)
    old = call("materials")["topic"]["evidence"]
    assert choose(call, "layers", old) == "chosen"
    finish(LESSON)
    with sessions.begin() as db:
        target = asset(db, room["owner"], room["cid"], SOURCE)
    run, call, finish, _ = begin(client, room, "下一步", path)
    assert choose(call, "layers", old) == "missing_source"
    blocked = finish(None, "课件库是空的")
    assert "课件库是空的" not in blocked["text"] and "1 份" in blocked["text"]
    assert blocked["data"]["guide_retry"] == run["id"]
    retry, replay, done, _ = begin(client, room, "继续", path, dispatched=False)
    assert retry["payload"]["guide_request"]["previous"] == first["id"]
    with sessions() as db:
        guide = study_execution.guidance(db, retry, int(time.time()))
    fresh = json.loads(guide.split("\n")[-1])["本轮实时资料"]
    assert fresh["inventory"]["readable"] == 1 and "topic" not in fresh
    page = fresh["files"][0]["pages"][0]
    assert page["excerpt"] == SOURCE and old not in guide and "_id" not in fresh["files"][0]
    assert SOURCE not in str(retry["payload"]["guide_pages"])
    agent_store.persist(retry["id"], retry["lease"], dispatched=True, payload=retry["payload"])
    assert choose(replay, "layers", old) == "missing_source"
    assert choose(replay, "layers", page["evidence"]) == "chosen"
    result = done(LESSON)["data"]
    assert result["study_guide"]["root"] == first["id"] and result["study_guide"]["step"] == 2
    assert result["activities"][0]["source"]["asset_id"] == target
    assert "guide_retry" not in client.get(path).json()["messages"][-3]["data"]


def test_exact_preview_for_late_page_and_invalidated_digest(room, client):
    with sessions.begin() as db:
        db.execute(pages.insert().values(asset_id=room["source"], page=98, body="第98页"+SOURCE,
                                         folded="第98页"+SOURCE.casefold()))
    run, call, finish, path = begin(client, room)
    location = call("materials", material="第5章 信道容量.pdf", page=98)["files"][0]["pages"][0]
    assert choose(call, "layers", location["evidence"]) == "chosen"
    finish(LESSON)
    current, _, cancel, _ = begin(client, room, "下一步", path, dispatched=False)
    with sessions() as db:
        prompt = study_execution.guidance(db, current, int(time.time()))
        first_page = json.loads(prompt.split("\n")[-1])["本轮实时资料"]["files"][0]["pages"][0]
        assert first_page["page"] == 98 and first_page["excerpt"] == "第98页"+SOURCE
    cancel(state="cancelled")
    with sessions.begin() as db:
        db.execute(update(pages).where(pages.c.asset_id == room["source"], pages.c.page == 98).values(body="新内容"))
    assert "进度变了" in local(client, "继续", path, guide_action="next", guide_run=run["id"])["text"]


def test_guidance_uses_the_original_sunday_after_monday(room, client):
    zone = ZoneInfo("Asia/Shanghai")
    first = int(datetime(2026, 12, 13, 23, 55, tzinfo=zone).timestamp())
    monday = first + 600
    run, _, cancel, _ = begin(client, room, dispatched=False)
    run.update(created=first * 1000)
    with sessions() as db:
        prompt = study_execution.guidance(db, run, monday)
    assert json.loads(prompt.split("\n")[-1])["考试日期（按提出目标当天计算）"] == "2026-12-16"
    cancel(state="cancelled")

def test_check_relation_wording_and_preserve_evidence_for_old_maps():
    from learning.study_graph import components, neighbours, unify_labels
    from learning.study_skills import concept_key, Graph
    piece = "只有收到确认才能切换序号。"
    pairs = [
        dict(start="收到确认", relation="是切换序号的前提", end="切换序号", evidence=piece),
        dict(start="二元对称信道", relation="容量为", end="C = 1 - H(p)，单位比特/次"),
        dict(start="C = 1 - H(p) 比特/次", relation="当 p = 0.5 时等于", end="0 比特/次"),
        dict(start="C = 1 - H(p) 比特/次", relation="当 p = 1 时等于", end="1 比特/次"),
    ]
    saved = {"edges": pairs}
    assert Graph.model_validate(saved).edges[0].relation == "前提是"
    unify_labels(saved)
    current = saved["edges"]
    assert current[0] == dict(start="切换序号", relation="前提是", end="收到确认", evidence=piece)
    assert current[1]["end"] == current[2]["start"] == current[3]["start"]
    assert len(components(current)) == 2
    adjacent = neighbours(current)
    assert adjacent[0] == []
    assert [x["index"] for x in adjacent[1]] == [2, 3]
    assert [(x["index"], x["title"]) for x in adjacent[2]] == [(1, "往前看"), (3, "同一起点")]
    assert concept_key("F = 1，单位 N") != concept_key("F = 1 n")
    assert concept_key("L = 1，单位 m²") != concept_key("L = 1 m2")
    assert concept_key("F = 1，单位 N") == concept_key("F = 1 N")


def test_general_to_graph_does_not_turn_assistant_prose_into_an_original(room, client):
    from learning.study_skills import input_for
    with sessions.begin() as db:
        db.execute(update(Asset).where(Asset.course_id == room["cid"]).values(course_id=room["other"]))
    first, call, finish, path = begin(client, room)
    assert choose(call, "layers", call("materials")["topic"]["evidence"]) == "chosen"
    finish(LESSON)
    run, _, _, _ = begin(client, room, "把刚才的内容画成知识图谱", path)
    p = run["payload"]
    p.update(source_info=dict(course_id=room["cid"], course="通信原理"))
    with sessions() as db:
        data = input_for(db, run)
        assert data["general"] and data["material"] == ""
        assert FOCUS in data["request"] and "课件" not in data["request"]
    p.update(study_product=dict(basis="general", focus="反码",
        edges=[dict(start="取反", end="原值", relation="再次取反得到", evidence="")]))
    agent_store.persist(run["id"], run["lease"], payload=p)
    agent_store.finish(run["id"], run["lease"], "completed")
    d = client.get(path).json()["messages"][-1]["data"]
    assert d["study_guide"]["root"] == first["id"] and d["study_guide"]["basis"] == "general"
    assert d["activities"][0]["source"]["basis"] == "general"


def test_revised_graph_quote_is_checked_again_and_bad_review_never_published(monkeypatch):
    from fastapi import HTTPException
    from learning.study_skills import finalize_skill
    draft = {"edges": [dict(start="翻转", end="恢复", relation="取反后", evidence=SOURCE)]}
    def incorrect(url, owner, session, prompt, schema, *args, **kw):
        assert "学生看到的句子" in prompt and "翻转取反后恢复" in prompt
        return schema.model_validate(dict(verdict="revise", replacement={"edges": [
            dict(start="信道", end="噪声", relation="引入", evidence="一段不存在的引文")]}))
    monkeypatch.setattr(study_review, "generate", incorrect)
    with pytest.raises(HTTPException) as err:
        finalize_skill("http://local", uid(), "graph", draft, SOURCE)
    assert err.value.status_code == 422
