"""Candidate chat contract. Real app, authenticated sessions and PDFium. No model call."""
import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from learning.main import app
from test_workspace_context import reader, exercise_worker  # noqa: F401


@pytest.fixture
def client():
    with TestClient(app, base_url="https://testserver", headers={"X-Learning-Client":"1"}) as c:
        yield c


def ask(client, conversation, text, worker=exercise_worker, **fields):
    request = dict(id=str(uuid4()), text=text, view_id="chat-window", focus_epoch=29,
                   config={"auto_route":True})
    request.update(fields)
    endpoint = conversation + "/turns"
    client.post(endpoint, json=request).raise_for_status()
    client.post(endpoint, json=request).raise_for_status()
    observed = worker(request["id"])
    messages = client.get(conversation).raise_for_status().json()["messages"]
    events = [json.loads(line) for line in client.get("/api/agent/runs/" + request["id"] + "/events").raise_for_status().iter_lines()]
    return observed, messages, [event["data"] for event in events if event["event"]=="workspace_action"]


def test_recent_explicit_and_topic_navigation(client,reader):
    login, cid, snap = reader
    aid=snap["target"]["id"]
    client.put("/api/workspace/reading-state", json={"source":{"asset_id":aid,"page":7}}).raise_for_status()
    for text, page in [("打开最近课件",7),("打开 lecture 第18页",18),("打开 lecture 讲 LOAD_19 那页",19)]:
        observed, messages, actions=ask(client,cid,text)
        assert not observed and len(actions)==1, (messages[-1], actions)
        action, = actions
        assert action["target"]["page"]==page and action["target"]["id"]==aid
        assert action["explicit"] and action["view_id"]=="chat-window" and action["expected_focus_epoch"]==29
        state_url=f"/api/agent/runs/{action['run_id']}"
        assert client.get(state_url).raise_for_status().json()["workspace_action"]==action
        ack=f"/api/agent/runs/{action['run_id']}/workspace-actions/{action['action_id']}/ack"
        body={"view_id":"chat-window","status":"applied","revision":action["target"]["revision"]}
        assert client.post(ack,json={**body,"view_id":"other"}).status_code==404
        client.post(ack,json=body).raise_for_status()
        client.post(ack,json=body).raise_for_status()
        assert "workspace_action" not in client.get(state_url).raise_for_status().json()
        assert "workspace_action" not in [json.loads(line)["event"] for line in client.get(f"/api/agent/runs/{action['run_id']}/events").iter_lines()]
    login(1)
    assert client.get("/api/workspace/context-snapshots/"+action["workspace_ref"]).status_code==404


def test_chinese_topic_and_ambiguous_page_do_not_open_a_wrong_page(client,reader):
    from productivity_fixture import pdf
    _,cid,_=reader
    content=pdf(19,{1:"学习目标：入射波", 18:"传输线的反射系数及物理意义", 19:"入射波的相位"})
    asset=client.post("/api/files",params={"name":"第三讲 TEM波传输线讲义.pdf"},content=content).raise_for_status().json()
    try:
        for phrase in ("打开 TEM 波传输线讲反射系数那页","打开第三讲 TEM 波传输线讲义第十八页"):
            _,history,actions=ask(client,cid,phrase)
            assert len(actions)==1,history[-1]["text"]
            assert actions[0]["target"]["id"]==asset["id"] and actions[0]["target"]["page"]==18
        _,history,actions=ask(client,cid,"打开 TEM 波传输线讲入射波那页")
        assert not actions and "1、19" in history[-1]["text"]
    finally:
        client.delete("/api/files/"+asset["id"]).raise_for_status()


def test_html_ownership_and_isolation(client,reader):
    login, cid, snap = reader
    file=client.post("/api/files?name=Smith.html",content=b"<button onclick='this.textContent=1'>tap</button>").raise_for_status().json()
    url="/api/agent/files/"+file["id"]+"/interactive"
    result=client.get(url).raise_for_status()
    assert "onclick=" in result.text
    policy=result.headers["content-security-policy"]
    assert "sandbox allow-scripts" in policy and "allow-same-origin" not in policy and "connect-src 'none'" in policy
    assert client.get("/api/agent/files/"+snap["target"]["id"]+"/interactive").status_code==415
    login(1)
    assert client.get(url).status_code==404
    login(0)
    client.delete("/api/files/"+file["id"]).raise_for_status()


def test_quote_and_open_without_navigation_authority(client,reader,monkeypatch):
    _,cid,snap=reader
    refused = client.post(cid+"/turns",json={"id":str(uuid4()),"text":"请帮我思考","reasoning_effort":"high",
        "view_id":"test","focus_epoch":1})
    assert refused.status_code==422 and "深度思考" in refused.json()["detail"]
    monkeypatch.setattr("learning.terra.enabled",lambda _:True)
    observed, messages, actions=ask(client,cid,"你好")
    assert not actions and "next_action" not in messages[-1]["data"]
    quoted=messages[-1]["id"]
    observed, messages, actions=ask(client,cid,"用费曼学习法，先让我讲",quoted_message_id=quoted,
        help_level="light",reasoning_effort="high")
    assert messages[-2]["data"]["context"]["quoted_message_id"]==quoted
    assert observed["payload"]["method"]=="feynman"
    assert not actions and "轻度帮助" in observed["prompt"] and observed["payload"]["reasoning_effort"]=="high"
    assert "An answer to the original question" in observed["prompt"]


def test_message_collect_stable_and_latest_by_kind(client,reader,monkeypatch):
    from learning import workspace
    from learning.usage_summary import fact_check
    login,cid,snap=reader
    aid=snap["target"]["id"]
    client.put("/api/workspace/reading-state",json={"source":{"asset_id":aid,"page":7}}).raise_for_status()
    docs={}
    def upstream(method,url,json=None,**_):
        key=url.split("/")[-1]
        if method=="POST":
            key=str(uuid4())
            docs[key]={"id":key,**json,"revision":0}
        elif method=="PUT":
            assert docs[key]["revision"]==json["expected_revision"]
            docs[key].update(json,revision=docs[key]["revision"]+1)
        elif key=="documents":
            return {"documents":list(docs.values())}
        return dict(docs[key])
    monkeypatch.setattr(workspace,"upstream",upstream)
    monkeypatch.setattr("learning.agent_worker.upstream",upstream)
    _,messages,_=ask(client,cid,"什么是反射？")
    path=cid+"/messages/"+messages[-1]["id"]+"/collect"
    first=client.post(path,json={}).raise_for_status().json()
    assert first["created"] and first["content"]=="An answer to the original question"
    another=client.post("/api/workspace/notes",json={"id":str(uuid4()),"title":"第二篇","content":"例题上限 R1-4311"}).raise_for_status().json()
    original,initial_messages,_=ask(client,cid,"请解释这段笔记",note_id=another["id"])
    assert "R1-4311" in original.get("prompt",""), initial_messages[-1]["text"]
    client.put("/api/workspace/notes/"+another["id"],json={"title":"我的新笔记","content":"例题上限 R2-7920","revision":another["revision"]}).raise_for_status()
    again=client.post(path,json={}).raise_for_status().json()
    assert not again["created"] and first["id"]==again["id"] and len(docs)==2
    _,history,actions=ask(client,cid,"打开最近笔记")
    assert actions[0]["target"]=={"kind":"note","id":another["id"]}
    assert history[-1]["data"]["next_action"]["source"]["note_id"]==another["id"]
    _,_,actions=ask(client,cid,"打开最近课件")
    assert actions[0]["target"]["page"]==7
    current,history,_=ask(client,cid,"请解释这段笔记",note_id=another["id"])
    assert fact_check(model="fixture",operation="note",layer="context",case="source_revision",
        answer=current["prompt"],required=["R2-7920"],forbidden=["R1-4311"])["recovered"]
    assert history[-2]["data"]["context"]["note_id"]==another["id"]
    client.delete("/api/workspace/notes/"+another["id"]).raise_for_status()
    history=client.get(cid).raise_for_status().json()["messages"]
    assert history[-2]["data"]["context"]=={"workspace_unavailable":True}
    _,history,actions=ask(client,cid,"打开最近笔记")
    assert not actions and not history[-1]["data"].get("next_action")
    # A native card or a file-only reply may legitimately have no text.
    from learning.agent_store import append_message
    from learning.db import sessions
    file=client.post("/api/files?name=Smith.html",content=b"<p>chart</p>").raise_for_status().json()
    card_id,file_id=str(uuid4()),str(uuid4())
    with sessions.begin() as db:
        append_message(db,cid.split("/")[-1],card_id,"assistant","",
            {"products":[{"mastery_question":{"question_id":"one","prompt":"哪一个等式正确？",
                "options":[{"label":"A","body":"x=1"},{"label":"B","body":"x=2"}],
                "expected_answer":"private-key-for-grading"}}]})
        append_message(db,cid.split("/")[-1],file_id,"assistant","",
            {"files":[{k:file[k] for k in ("id","name","size")}]})
    card_text="哪一个等式正确？\nA. x=1\nB. x=2"
    projected_card=client.get(cid).raise_for_status().json()["messages"][-2]["data"]
    assert projected_card["action_text"]==card_text and "private-key-for-grading" not in str(projected_card)
    for mid,expected in ((card_id,card_text),(file_id,f"[Smith.html](/api/agent/files/{file['id']}/interactive)")):
        endpoint=cid+"/messages/"+mid+"/collect"
        note=client.post(endpoint,json={}).raise_for_status().json()
        assert note["content"].strip()==expected
        assert client.post(endpoint,json={}).raise_for_status().json()["id"]==note["id"]
    observed,_,_=ask(client,cid,"请解释这个选项。",quoted_message_id=card_id)
    assert "x=2" in observed["prompt"] and "private-key-for-grading" not in observed["prompt"]
    client.delete("/api/files/"+file["id"]).raise_for_status()
    login(1)
    assert client.post(path,json={}).status_code==404


def test_direct_and_discussion_are_not_exams(client,reader,monkeypatch):
    import asyncio
    from sqlalchemy import update
    from learning import agent_store, agent_worker
    from learning.agent_schema import runs
    from learning.db import sessions

    received = {}
    async def stream(self,run,prompt,recover):
        received.update(prompt=prompt,payload=run["payload"])
        yield {"kind":"terminal","data":{"state":"completed","answer":"回答文本"}}

    async def empty(*args,**kwargs):
        return []

    def process(rid):
        lease = str(uuid4())
        with sessions.begin() as db:
            assert db.execute(update(runs).where(runs.c.id==rid,runs.c.state=="queued")
                .values(state="running",lease=lease,lease_until=agent_store.now_ms()+60000)).rowcount==1
        asyncio.run(agent_worker.execute(rid,lease))
        return received

    monkeypatch.setattr(agent_worker.QwenPaw,"stream",stream)
    monkeypatch.setattr(agent_worker.QwenPaw,"detail",empty)
    monkeypatch.setattr("learning.agent_schedules.collect_schedule_results",empty)
    monkeypatch.setattr("learning.agent_recall.recall",empty)
    monkeypatch.setattr("learning.agent_recall.synchronize",empty)
    _,cid,_=reader
    resolved,history,actions=ask(client,cid,"直接给完整解法",worker=process,help_level="light",method="socratic")
    assert "深度帮助" in resolved["prompt"] and "轻度帮助" not in resolved["prompt"]
    assert history[-1]["data"]["preferences"]["help_level"]=="deep"
    assert not actions and not resolved["payload"].get("method")
    resolved,history,actions=ask(client,cid,"什么是模拟考试？不要开始考试。")
    assert not actions and not resolved["payload"].get("practice")
    resolved,_,_=ask(client,cid,"不要直接给完整解法，给个提示",help_level="light")
    assert "轻度帮助" in resolved["prompt"]
    resolved,_,_=ask(client,cid,"用费曼式提问让我复述刚才的步骤。先只问一句，不要代我回答。",quoted_message_id=history[-1]["id"])
    assert resolved["payload"]["method"]=="feynman"
    for text in ("什么是费曼学习法？", "请介绍一下费曼学习法。", "怎么用费曼学习法？"):
        from learning.chat_policy import requested_method
        assert requested_method(text) is None
    resolved,_,_=ask(client,cid,"请用费曼式讲讲什么是电流。",method="socratic")
    assert resolved["payload"]["method"]=="feynman"
    resolved,_,_=ask(client,cid,"不要用费曼式，正常回答。",method="feynman",
        method_state={"kind":"feynman","session_id":str(uuid4()),"step":1})
    assert not resolved["payload"].get("method") and not resolved["payload"].get("method_state")


def test_practice_options_and_choice_reach_model(client,reader,monkeypatch):
    from types import SimpleNamespace
    from learning.db import sessions
    from learning.workspace_schema import activities
    owner=client.get("/api/me").raise_for_status().json()["id"]
    key=str(uuid4())
    options=["x=1","x=2","x=3"]
    with sessions.begin() as db:
        db.execute(activities.insert().values(id=key,owner=owner,kind="quiz",created=1,source={},
            product={"question":"x+1=2，求 x","options":options,"correct":0,"explanation":"两边同减一。"}))
    hint="先看 x+1=2 里两边有什么。对等式两边做什么相同运算可以去掉常数？"
    def model(url,user,session,prompt,*args,**kwargs):
        assert "x+1=2" in prompt and all(x in prompt for x in options)
        assert '"当前选择": "x=2"' in prompt
        return SimpleNamespace(text=hint)
    monkeypatch.setattr("learning.study.generate",model)
    path="/api/workspace/activities/"+key
    data=client.post(path+"/help",json={"choice":1,"level":"只给提示"}).raise_for_status().json()
    assert data["text"]==hint
    result=client.post(path+"/answer",json={"choice":0,"assistance":"none","revision":0}).raise_for_status().json()
    assert result["answer"]["help_count"]==1 and result["answer"]["assistance"]=="hint"


def test_failed_research_keeps_draft_scope_and_preferences(client,reader):
    from sqlalchemy import update
    from learning import agent_store
    from learning.agent_schema import runs
    from learning.db import sessions
    _,cid,snapshot=reader
    def interrupt(rid):
        lease=str(uuid4())
        with sessions.begin() as db:
            assert db.execute(update(runs).where(runs.c.id==rid,runs.c.state=="queued")
                .values(state="running",lease=lease,lease_until=agent_store.now_ms()+60000)).rowcount==1
        agent_store.finish(rid,lease,"interrupted",error="连接中断")
    aid=snapshot["target"]["id"]
    _,history,_=ask(client,cid,"整理这份材料",worker=interrupt,engine="deeptutor",
        capability="deep_research",method="research",config={"research_scope":"course"},
        help_level="light",attachment_ids=[aid])
    original,=[m for m in history if m["role"]=="user"]
    data=original["data"]
    assert data["can_restore"] and [item["id"] for item in data["files"]]==[aid]
    assert data["context"]["research_scope"]=="course" and data["context"]["method"]=="research"
    assert data["context"]["help_level"]=="light" and data["context"]["reasoning_effort"]=="high"


def test_scope_and_shared_memory_are_distinct(client,reader,monkeypatch):
    from sqlalchemy import update
    from learning.db import Asset,sessions
    from learning import attempt_evidence
    from learning.classroom_schema import terms,courses
    _,cid,snap=reader
    owner=client.get("/api/me").raise_for_status().json()["id"]
    a,b=str(uuid4()),str(uuid4())
    monkeypatch.setattr("learning.agent_recall.enabled",lambda:False)
    with sessions.begin() as db:
        assert attempt_evidence.enabled(db,owner)
        for i,course in enumerate((a,b)):
            term=str(uuid4())
            db.execute(terms.insert().values(id=term,owner=owner,name="学期"+str(i)))
            db.execute(courses.insert().values(id=course,term_id=term,owner=owner,name="同名课"))
        db.execute(update(Asset).where(Asset.owner==owner,Asset.id==snap["target"]["id"]).values(course_id=a))
    ask(client,cid,"参数是 A4311",source={"course_id":a})
    ask(client,cid,"参数是 B9385",source={"course_id":b})
    research,_,_=ask(client,cid,"核对 A 课中的参数 A7920",engine="deeptutor",
        capability="deep_research",attachment_ids=[snap["target"]["id"]])
    assert research["payload"]["course_hint"]==a
    assert "LOAD_18" in research["prompt"] and "A4311" in research["prompt"] and "B9385" not in research["prompt"]
    result,_,_=ask(client,cid,"请继续推导",attachment_ids=[snap["target"]["id"]])
    assert result["payload"]["course_hint"]==a and "A7920" in result["prompt"]
    assert "A4311" in result["prompt"] and "B9385" not in result["prompt"]
    client.put("/api/assistant/evidence/settings",json={"enabled":False}).raise_for_status()
    with sessions() as db:
        assert not attempt_evidence.enabled(db,owner)


def test_native_course_switch_reuses_only_its_own_session_and_history(client,reader,monkeypatch):
    """Exercise the worker and both wire adapters with isolated, stateful peers."""
    import asyncio
    from contextlib import asynccontextmanager
    import httpx
    from fastapi import HTTPException
    from sqlalchemy import select, update
    from learning import agent_store, agent_worker, agent_native, learning_tools
    from learning.agent_schema import native_sessions, runs
    from learning.classroom_schema import courses, terms
    from learning.db import sessions
    from learning.usage_summary import fact_check

    _,endpoint,_ = reader
    cid = endpoint.rsplit("/",1)[1]
    owner = client.get("/api/me").raise_for_status().json()["id"]
    a,b = str(uuid4()),str(uuid4())
    with sessions.begin() as db:
        for i,scope in enumerate((a,b)):
            term = str(uuid4())
            db.execute(terms.insert().values(id=term,owner=owner,name=f"学期{i}"))
            db.execute(courses.insert().values(id=scope,term_id=term,owner=owner,name="同名课"))

    requests, sessions_seen, memory = [], [], {}
    def reply(session, prompt):
        history = memory.setdefault(session, [])
        history.append(prompt)
        sessions_seen.append(session)
        # A wrong native session will bring back both parameter values even
        # when the latest application-built prompt has already been filtered.
        return " ".join(value for value in ("A4311","B9385") if any(value in text for text in history))

    def qwenpaw(request):
        if request.method == "GET":
            return httpx.Response(200,json=[])
        body = json.loads(request.content)
        assert "reconnect" not in body
        requests.append(body)
        answer = reply(body["session_id"],body["input"][0]["content"][0]["text"])
        packet = {"status":"completed","output":[{"type":"message","role":"assistant","content":answer}]}
        return httpx.Response(200,text="data: "+json.dumps(packet)+"\n\n")

    class Socket:
        async def send(self,raw):
            body = json.loads(raw)
            requests.append(body)
            self.session = body.get("session_id") or str(uuid4())
            self.answer = reply(self.session,body["content"])
        async def __aiter__(self):
            identity = {"session_id":self.session,"turn_id":str(uuid4())}
            yield json.dumps(dict(identity,type="content",content=self.answer,seq=1))
            yield json.dumps(dict(identity,type="done",metadata={"status":"completed"},seq=2))
        async def close(self):
            pass

    @asynccontextmanager
    async def connect(*args,**kwargs):
        yield Socket()

    async def empty(*args,**kwargs):
        return []

    original = httpx.AsyncClient
    monkeypatch.setattr(httpx,"AsyncClient",lambda **kw: original(transport=httpx.MockTransport(qwenpaw),**kw))
    monkeypatch.setattr(agent_native,"connect",connect)
    monkeypatch.setattr("learning.terra.enabled",lambda _:False)
    monkeypatch.setattr("learning.agent_schedules.collect_schedule_results",empty)
    monkeypatch.setattr("learning.agent_recall.synchronize",empty)
    monkeypatch.setattr(learning_tools,"runtime_owner",lambda request,db:owner)
    def process(rid):
        lease = str(uuid4())
        with sessions.begin() as db:
            assert db.execute(update(runs).where(runs.c.id==rid,runs.c.state=="queued")
                .values(state="running",lease=lease,lease_until=agent_store.now_ms()+60000)).rowcount==1
        asyncio.run(agent_worker.execute(rid,lease))
        return rid

    run_ids = {}
    for engine in ("qwenpaw","deeptutor","qwenpaw","deeptutor"):
        for scope,value in ((a,"A4311"),(b,"B9385")):
            text = "第七题，参数是 "+value if len(requests)<2 else "继续上面的第七题"
            rid,history,_ = ask(client,endpoint,text,worker=process,source={"course_id":scope},
                                engine=engine,capability="deep_research" if engine=="deeptutor" else "chat")
            assert history[-1]["role"] == "assistant" and history[-1]["text"] == value
            assert fact_check(model="fixture",operation=engine,layer="application",case="cross_course",
                answer=history[-1]["text"],required=[value],forbidden=["B9385" if scope==a else "A4311"])["recovered"]
            run_ids[scope] = rid
    assert len(set(sessions_seen)) == 4 and sessions_seen[:4] == sessions_seen[4:]
    assert all("session_id" not in requests[i] for i in (2,3))
    assert [requests[i]["session_id"] for i in (6,7)] == sessions_seen[2:4]
    reports = {a:str(uuid4()),b:str(uuid4())}
    with sessions.begin() as db:
        refs = db.execute(select(native_sessions).where(native_sessions.c.conversation_id==cid)).mappings().all()
        assert len(refs)==4 and len({r.synced_order for r in refs if r.synced_order>0})==4
        for scope,value in ((a,"A4311"),(b,"B9385")):
            agent_store.append_message(db,cid,reports[scope],"assistant","# "+value,
                {"products":[{"research_report":{}}]},run=run_ids[scope])
        identity = dict(user_id=owner,session_id=sessions_seen[0],channel="console")
        view = learning_tools.current_agent_conversation(learning_tools.ConversationRead(**identity),None,db)
        assert "A4311" in str(view) and "B9385" not in str(view)
        assert [item["message_id"] for item in view["reports"]] == [reports[a]]
        for kind,read in ((learning_tools.ReportRead,learning_tools.current_report),
                          (learning_tools.ConversationRead,learning_tools.current_agent_conversation)):
            assert "A4311" in str(read(kind(**identity,message_id=reports[a]),None,db))
            with pytest.raises(HTTPException) as denied:
                read(kind(**identity,message_id=reports[b]),None,db)
            assert denied.value.status_code==404


def test_profile_tail_survives_partial_edit_and_can_be_revoked(client,reader,monkeypatch):
    from learning.agent_worker import prompt_for
    from learning.db import sessions
    from learning.agent_memory import saved_profile
    import httpx
    _,cid,_=reader
    owner=client.get("/api/me").raise_for_status().json()["id"]
    # A local save must remain authoritative even when the mirror is offline.
    async def offline(*args, **kwargs):
        raise httpx.ConnectError("offline")
    monkeypatch.setattr(httpx.AsyncClient,"put",offline)
    monkeypatch.setattr(httpx.AsyncClient,"get",offline)
    profile={"style":"甲"*500,"rhythm":"乙"*400,"notes":"丙"*480+"以紫藤结尾"}
    url="/api/assistant/memory"
    saved=client.put(url,json=profile).raise_for_status().json()
    assert not saved["synced"] and len(saved["text"])>1200
    client.patch(url,json={"style":"先给一个例子。"}).raise_for_status()
    assert client.get(url).raise_for_status().json()["notes"]==profile["notes"]
    client.patch(url,json={"style":profile["style"]}).raise_for_status()
    for enabled in (True,False):
        if not enabled:
            client.put(url,json={}).raise_for_status()
        with sessions() as db:
            assert saved_profile(db,owner)==(saved["text"] if enabled else "")
        for engine in ("qwenpaw","deeptutor"):
            run={"id":str(uuid4()),"conversation_id":cid.split("/")[-1],"engine":engine,
                 "owner":owner,"payload":{},"text":"请解释。","capability":"chat"}
            prompt=prompt_for(run,{"synced_order":0})
            assert ("以紫藤结尾" in prompt)==enabled
            assert run["payload"]["preferences"]["profile"] is enabled


def test_debug_filter_and_metrics(tmp_path,monkeypatch):
    import time
    from learning.reply_style import clean_reply,public_error
    from learning.terra_gateway import report
    from learning.usage_summary import summarize
    assert clean_reply("<think>internal reasoning</think>结果")== "结果"
    assert clean_reply("前半句<think>unfinished",streaming=True)=="前半句"
    assert clean_reply("`<think>example</think>`")=="`<think>example</think>`"
    assert clean_reply("<analysis>`secret` ```py\nprint(1)\n```</analysis>可见")=="可见"
    assert clean_reply("公开正文<think>`inner`",streaming=True)=="公开正文"
    assert clean_reply("公开正文<analy",streaming=True)=="公开正文"
    assert "bad-host" not in public_error("provider Error: https://bad-host")
    assert clean_reply("agent_id:private\n公开正文")=="公开正文"
    path=tmp_path/"metrics.jsonl"
    monkeypatch.setenv("ALAN_USAGE_FILE",str(path))
    report({"status":"completed","usage":{"input_tokens":200,"input_tokens_details":{"cached_tokens":50}}},time.monotonic(),"tools","high",.8)
    report({"status":"failed"},time.monotonic(),"tools","high")
    result,=summarize([json.loads(row) for row in path.read_text().splitlines()])
    assert result["requests"]==2 and result["usage_coverage"]==result["failure_fraction"]==.5
    assert result["cached_fraction"]==.25 and result["median_first_seconds"]==.8
    assert result["fact_recall"] is None


def test_non_equation_crop_and_coverage(client,reader,monkeypatch):
    from base64 import b64encode
    from io import BytesIO
    from PIL import Image
    from unittest.mock import Mock
    from learning.chat_attachments import page_coverage
    _,_,snap=reader
    image=BytesIO()
    Image.new("RGB",(32,32),"white").save(image,"PNG")
    body={"page":1,"image":"data:image/png;base64,"+b64encode(image.getvalue()).decode(),
          "question":"请说明文学插图构图的作用","level":"完整讲解"}
    monkeypatch.setenv("ALAN_VISION_URL","https://test.invalid/v1/chat/completions")
    monkeypatch.setenv("ALAN_VISION_KEY","unit-test")
    monkeypatch.setenv("ALAN_VISION_MODEL","isolated")
    post=Mock()
    post.return_value.json.return_value={"choices":[{"message":{"content":"没有看清画面内容，请重新圈选。"},"finish_reason":"stop"}]}
    monkeypatch.setattr("learning.visual_study.httpx.post",post)
    response=client.post("/api/workspace/materials/"+snap["target"]["id"]+"/visual-question",json=body).raise_for_status().json()
    assert not response["checked"]
    prompt=post.call_args.kwargs["json"]["messages"][0]["content"]
    assert "文学插图" in prompt and "仅当图片" in prompt
    coverage=page_coverage([{"asset_id":"one","pages":7,"excerpts":[{"page":1},{"page":4,"truncated":True},{"page":7}],"images":[{"page":3}]}])
    assert coverage["one"]=={"count":7,"first":2,"missing":"2、4–6","included":"1、3、7"}


def test_conversation_recording_html_region_and_revocation(client,reader):
    from learning.agent_store import append_message
    from learning.classroom_schema import terms,courses,lessons,recordings
    from learning.db import sessions
    _,cid,snap=reader
    owner=client.get("/api/me").raise_for_status().json()["id"]
    term,course,lesson,audio=(str(uuid4()) for _ in range(4))
    with sessions.begin() as db:
        db.execute(terms.insert().values(id=term,owner=owner,name="测试学期"))
        db.execute(courses.insert().values(id=course,owner=owner,term_id=term,name="课堂例题"))
        db.execute(lessons.insert().values(id=lesson,owner=owner,course_id=course,starts=1,ends=2,
            chapter="课堂",cancelled=False))
        db.execute(recordings.insert().values(id=audio,owner=owner,lesson_id=lesson,size=0,received=0,
            sha256="0"*64,status="ready",segments=[dict(text="开场",start_ms=0,end_ms=1500),
            dict(text="要核对的这一句",start_ms=3201,end_ms=5000)]))
    _,history,actions=ask(client,cid,"回听这句",source={"course_id":course,"recording_id":audio,"segment":1})
    assert actions[0]["op"]=="open_recording" and actions[0]["target"]["start_ms"]==3201
    assert history[-1]["data"]["next_action"]["source"]["segment"]==1
    asset=client.post("/api/files?name=chart.html",content=b"<p>chart</p>").raise_for_status().json()
    with sessions.begin() as db:
        append_message(db,cid.split("/")[-1],str(uuid4()),"assistant","交互图",
            {"files":[{k:asset[k] for k in ("id","name","size")}]})
    _,history,actions=ask(client,cid,"显示刚才那张图")
    assert actions[0]["op"]=="open_html" and actions[0]["target"]["id"]==asset["id"]
    assert history[-1]["data"]["next_action"]["source"]["asset_id"]==asset["id"]
    client.delete("/api/files/"+asset["id"]).raise_for_status()
    after=client.get(cid).raise_for_status().json()["messages"]
    assert after[-1]["data"]["context"]["workspace_unavailable"]
    assert not after[-1]["data"].get("next_action")
    key=client.post("/api/workspace/context-snapshots",json=snap).raise_for_status().json()["workspace_ref"]
    _,_,actions=ask(client,cid,"圈出这里",workspace_ref=key)
    assert actions[0]["op"]=="focus_region" and actions[0]["workspace_ref"]==key
    assert actions[0]["selection"]["rects"]==snap["selection"]["rects"]


def test_declining_guidance_is_not_declining_the_requested_solution():
    from learning.chat_policy import direct_solution
    assert direct_solution("不用再引导了，直接给我完整推导。")
    assert direct_solution("先别用提问法。给我详细讲解吧")
    assert not direct_solution("别直接给答案，只点拨我一下")
    assert not direct_solution("不必给我完整过程，提醒我下一步先做什么")
