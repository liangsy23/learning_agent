"""HTTP, PostgreSQL and actual PDFium extraction; stop at the model boundary."""
import asyncio
from base64 import b64decode
from hashlib import sha256
from io import BytesIO
import json
from uuid import uuid4

import pytest
from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from sqlalchemy import update

from learning import agent_store, agent_worker
from learning.agent_schema import runs
from learning.db import Binding, sessions

SNAPSHOTS = "/api/workspace/context-snapshots"


def course_pdf():
    writer = PdfWriter()
    font = DictionaryObject({NameObject(k): NameObject(v) for k, v in [
        ("/Type", "/Font"), ("/Subtype", "/Type1"), ("/BaseFont", "/Helvetica")]})
    for i in range(1, 20):
        page = writer.add_blank_page(width=300, height=300)
        if i == 18:
            page.rotate(90)
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F"): font})})
        stream = DecodedStreamObject()
        stream.set_data(f"0 0 1 rg 12 180 130 30 re f 0 g BT /F 10 Tf 15 240 Td (LOAD_{i}) Tj "
                        f"0 -210 Td (NEIGHBOUR_{i}) Tj ET".encode())
        page[NameObject("/Contents")] = writer._add_object(stream)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


@pytest.fixture
def reader(accounts, client):
    names, password = accounts

    def login(index):
        return client.post("/api/login", json={"name": names[index], "password": password}).raise_for_status().json()

    owner = login(0)["id"]
    cid = client.post("/api/agent/conversations", json={}).raise_for_status().json()["id"]
    with sessions.begin() as db:
        db.add(Binding(owner=owner, qwenpaw="http://127.0.0.1:1/chat/" + owner,
                       deeptutor="http://127.0.0.1:1/research/" + owner, tool_digest=uuid4().hex))
    pdf = course_pdf()
    asset = client.post("/api/files?name=lecture.pdf", content=pdf).raise_for_status().json()["id"]
    base = "/api/workspace/materials/" + asset
    revision = client.get(base + "/revision").raise_for_status().json()["revision"]
    assert revision == client.get(base + "/pdf").headers["X-Workspace-Revision"] == sha256(pdf).hexdigest()
    target = {"kind": "material", "id": asset, "revision": revision, "page": 18}
    body = {"view_id": "window-1", "focus_epoch": 41, "target": target,
            "selection": {"kind": "region", "rects": [[.03, .12, .5, .3]]}}
    yield login, "/api/agent/conversations/" + cid, body
    login(0)
    client.delete("/api/files/" + asset)


def exercise_worker(rid):
    lease = str(uuid4())
    with sessions.begin() as db:
        result = db.execute(update(runs).where(runs.c.id == rid, runs.c.state == "queued")
            .values(state="running", lease=lease, lease_until=agent_store.now_ms()+60000))
        assert result.rowcount == 1
    received = {}

    async def inspect(run, lease, *_):
        _, ref = agent_store.load_execution(rid, lease)
        received.update(prompt=agent_worker.prompt_for(run, ref), payload=run["payload"],
                        images=run.get("native_images", []))
        agent_store.finish(rid, lease, "completed", answer="An answer to the original question")

    asyncio.run(agent_worker.execute(rid, lease, local_turn=inspect))
    return received


def test_18_to_19_turn_replay_return_and_revocation(reader, client):
    login, conversation, body = reader
    first = client.post(SNAPSHOTS, json=body).raise_for_status().json()
    key = first["workspace_ref"]
    assert client.post(SNAPSHOTS, json=body).json()["workspace_ref"] == key
    assert first["selection"]["text"] == "LOAD_18"
    page19 = {"asset_id": body["target"]["id"], "page": 19}
    client.put("/api/workspace/reading-state", json={"source": page19, "position": 530}).raise_for_status()
    request = {"id": str(uuid4()), "text": "这里呢？", "workspace_ref": key,
               "config": {"auto_route": True}, "help_level": "light", "reasoning_effort": "high",
               "method": "socratic"}
    path = conversation + "/turns"
    assert client.post(path, json={**request, "source": page19}).status_code == 409
    assert client.post(path, json=request).status_code == 202
    assert client.post(path, json=request).status_code == 202
    assert client.post(path, json={**request, "workspace_ref": str(uuid4())}).status_code == 409
    assert client.post(path, json={**request, "id": str(uuid4())}).status_code == 409
    observed = exercise_worker(request["id"])
    assert "LOAD_18" in observed["prompt"] and "LOAD_19" not in observed["prompt"]
    assert "轻度帮助" in observed["prompt"] and "苏格拉底" in observed["prompt"]
    assert observed["payload"]["reasoning_effort"] == "high"
    assert observed["payload"]["source_info"]["selection"] == first["selection"]
    image = Image.open(BytesIO(b64decode(observed["images"][0]["image_url"].split(",")[1])))
    assert image.size == (600, 360)
    assert image.getpixel((120, 280))[2] > 200 and image.getpixel((120, 280))[0] < 40
    result = client.get(conversation).raise_for_status().json()
    assert len(result["messages"]) == 2
    assert all(msg["data"]["context"]["workspace"] == first for msg in result["messages"])
    run = "/api/agent/runs/" + request["id"]
    def events():
        return [json.loads(line) for line in client.get(run + "/events").raise_for_status().iter_lines()]
    action = next(event["data"] for event in events() if event["event"] == "workspace_action")
    assert action["target"] == body["target"] and action["expected_focus_epoch"] == 41
    assert action["op"] == "focus_region"
    path = run + "/workspace-actions/" + action["action_id"] + "/ack"
    receipt = {"view_id": body["view_id"], "status": "applied", "revision": body["target"]["revision"]}
    assert client.post(path, json={**receipt, "view_id": "other"}).status_code == 404
    assert client.post(path, json={**receipt, "revision": "0"*64}).status_code == 409
    assert client.post(path, json=receipt).status_code == 200
    assert client.post(path, json=receipt).status_code == 200
    assert client.post(path, json={**receipt, "status": "failed"}).status_code == 409
    assert [e["event"] for e in events() if e["event"].startswith("workspace_action")] == ["workspace_action_ack"]
    assert client.get(SNAPSHOTS + "/" + key).json() == first
    state = client.get("/api/workspace/reading-state").json()
    assert state["position"] == 530 and state["source"]["page"] == 19

    login(1)
    assert client.get(SNAPSHOTS + "/" + key).status_code == 404
    assert client.post(SNAPSHOTS, json=body).status_code == 404
    assert client.post(path, json=receipt).status_code == 404
    login(0)
    follow = {"id": str(uuid4()), "text": "继续核对", "quoted_message_id": result["messages"][1]["id"],
              "workspace_ref": key, "engine": "deeptutor", "capability": "deep_research"}
    assert client.post(conversation + "/turns", json=follow).status_code == 202
    research = exercise_worker(follow["id"])
    assert "An answer to the original question" in research["prompt"]
    assert "LOAD_18" in research["prompt"] and "LOAD_19" not in research["prompt"]
    assert research["images"] == [] and "未收到图片" in research["prompt"]
    duplicate = {"id": str(uuid4()), "text": "再问一次", "workspace_ref": key}
    assert client.post(conversation + "/turns", json=duplicate).status_code == 202
    client.delete("/api/files/" + page19["asset_id"]).raise_for_status()
    assert not exercise_worker(duplicate["id"])
    assert client.get(SNAPSHOTS + "/" + key).status_code == 404
    old = client.get(conversation).raise_for_status()
    assert "LOAD_18" not in old.text and old.json()["messages"][0]["data"]["context"]["workspace_unavailable"]


def test_original_page_validates_text_bounds_and_version(reader, client):
    _, conversation, body = reader
    def post(**fields):
        return client.post(SNAPSHOTS, json={**body, **fields})
    assert post(target={**body["target"], "revision": "0"*64}).status_code == 409
    assert post(target={**body["target"], "page": 20}).status_code == 422
    assert post(selection={"kind": "region", "rects": [[.9, 0, .3, 1]]}).status_code == 422
    assert post(selection={"kind": "text", "text": "FAKE CONTENT"}).status_code == 409
    assert post(selection={"kind": "text", "text": "LOAD_ 18"}).json()["selection"]["text"] == "LOAD_18"
    assert client.post(conversation + "/turns", json={"id": str(uuid4()), "text": "quote",
        "quoted_message_id": str(uuid4())}).status_code == 404


@pytest.mark.parametrize("zl,expected", [(100,1.), (50,0.), (75,.6), (25,-1.)])
def test_wave_math_uses_line_and_load_values(zl, expected):
    from learning.workspace_methods import compute
    state = {"z0": 50, "zl": zl, "voltage": 3}
    assert compute(state)["reflected_voltage"] == pytest.approx(expected)
    assert compute({**state, "z0": 75, "zl": 37.5})["gamma"] == pytest.approx(-1/3)


def test_trials_are_explicit_immutable_and_owned(client, reader):
    login, conversation, _ = reader
    state = {"kind":"wave", "z0":50, "zl":25, "voltage":3, "phase":.74}
    cid = conversation.split("/")[-1]
    body = {"id":str(uuid4()), "conversation_id":cid, "state":state}
    path = "/api/workspace/methods"
    assert client.post(path+"/waves", json={**body, "state":{**state,"z0":0}}).status_code == 422
    assert client.post(path+"/waves", json=body).raise_for_status().json()["result"]["reflected_voltage"] == -1
    assert client.post(path+"/waves", json=body).is_success
    assert client.post(path+"/waves", json={**body,"state":{**state,"voltage":5}}).status_code == 409
    assert len(client.get(path).json()["items"]) == 1
    key = path + "/" + body["id"]
    change = {"revision":1, "status":"later"}
    login(1)
    assert not client.get(path).json()["items"]
    assert client.patch(key,json=change).status_code == 404
    assert client.post(path+"/waves",json=body).status_code == 404
    login(0)
    assert client.patch(key,json=change).json()["revision"] == 2
    assert client.patch(key,json=change).json()["revision"] == 2
    assert not client.get(path).json()["items"]
    assert client.patch(key,json={**change, "status":"done"}).status_code == 409
    assert client.patch(key,json={"revision":2, "status":"active"}).json()["revision"] == 3
    assert client.get(path).json()["items"][0]["state"] == state
    turn = {"id":str(uuid4()), "text":"为什么朝下？", "method":"visual", "method_state":state}
    assert client.post(conversation+"/turns",json={**turn,"method":"socratic"}).status_code == 422
    client.post(conversation+"/turns",json=turn).raise_for_status()
    assert client.post(conversation+"/turns",json={**turn,"method_state":{**state,"zl":75}}).status_code == 409
    observation = exercise_worker(turn["id"])
    assert '"reflected_voltage": -1.0' in observation["prompt"]
    question = client.get(conversation).json()["messages"][0]
    assert question["data"]["context"]["method_state"] == state
    quote = {"id":str(uuid4()), "text":"上一次为何不同？", "quoted_message_id":question["id"],
             "method":"visual", "method_state":{**state, "zl":75}}
    client.post(conversation+"/turns",json=quote).raise_for_status()
    prompt = exercise_worker(quote["id"])["prompt"]
    assert '"original_trial"' in prompt and '"reflected_voltage": -1.0' in prompt
    assert '"zl": 75.0' in prompt


def test_three_message_snapshots_and_two_saved_wave_origins(reader, client):
    _, conversation, _ = reader
    cid = conversation.rsplit("/", 1)[1]
    path = "/api/workspace/methods"
    initial = {"kind": "wave", "z0": 50, "zl": 75, "voltage": 3, "phase": .74}
    sent, saved = [], {}
    for i, (load, phase, volts) in enumerate(((100, .24, 1.0), (25, .51, -1.0), (50, .88, 0.0))):
        state = {**initial, "zl": load, "phase": phase, "origin": f"第 {i+1} 题 · 课件第 {18+i} 页"}
        sent.append(state)
        turn = {"id": str(uuid4()), "text": "现在的反射电压是多少？", "method": "visual", "method_state": state}
        client.post(conversation+"/turns", json=turn).raise_for_status()
        prompt = exercise_worker(turn["id"])["prompt"]
        assert f'"reflected_voltage": {volts}' in prompt
        if i < 2:
            key = str(uuid4())
            client.post(path+"/waves", json={"id": key, "conversation_id": cid, "state": state}).raise_for_status()
            saved[key] = state
    history = client.get(conversation).raise_for_status().json()["messages"]
    assert [m["data"]["context"]["method_state"] for m in history if m["role"] == "user"] == sent
    cards = client.get(path, params={"conversation_id": cid, "method": "visual"}).raise_for_status().json()["items"]
    assert {item["id"]: item["state"] for item in cards} == saved


@pytest.mark.parametrize("method", ["socratic","feynman"])
def test_teaching_keeps_original_words_and_guards_step(client,reader,method):
    login,conversation,_ = reader
    sid = str(uuid4())
    path = conversation+"/turns"
    state = {"kind":method,"session_id":sid,"step":1}
    first = {"id":str(uuid4()), "text":"向左传播所以电压为负？", "method":method, "method_state":state}
    assert client.post(path,json=first).status_code == 202
    exercise_worker(first["id"])
    assert client.post(path,json={**first,"id":str(uuid4())}).status_code == 409
    second = {**first,"id":str(uuid4()),"text":"传播方向和电压的正负要分开看", "method_state":{**state,"step":2}}
    client.post(path,json=second).raise_for_status()
    prompt = exercise_worker(second["id"])["prompt"]
    assert first["text"] in prompt and second["text"] in prompt
    assert ("只问一个问题" if method=="socratic" else "第一遍解释") in prompt
    saved = client.get("/api/workspace/methods").json()["items"]
    assert len(saved) == 1 and saved[0]["first"] == first["text"] and saved[0]["latest"] == second["text"]
    login(1)
    assert not client.get("/api/workspace/methods").json()["items"]


def test_feynman_reopens_exact_first_and_latest_message_with_current_access(reader, client):
    login, conversation, body = reader
    sid = str(uuid4())
    for step, page in enumerate((18, 19), start=1):
        snapshot = client.post(SNAPSHOTS, json={**body, "target": {**body["target"], "page": page},
                                                "selection": None}).raise_for_status().json()
        turn = {"id": str(uuid4()), "text": f"我对第 {page} 页的理解", "method": "feynman",
                "workspace_ref": snapshot["workspace_ref"],
                "method_state": {"kind": "feynman", "session_id": sid, "step": step}}
        client.post(conversation+"/turns", json=turn).raise_for_status()
        exercise_worker(turn["id"])
    params = {"conversation_id": conversation.rsplit("/", 1)[1], "method": "feynman"}
    path = "/api/workspace/methods"
    card = client.get(path, params=params).raise_for_status().json()["items"][0]
    assert "first_reference" not in client.get(path).json()["items"][0]
    def resolve(anchor):
        message_id = card[anchor]
        response = client.get(conversation+f"/messages/{message_id}/context").raise_for_status()
        message = next(m for m in response.json()["messages"] if m["id"] == message_id)
        assert message["role"] == "user"
        return message["data"]["context"]
    assert resolve("first_reference")["source"]["page"] == 18
    assert resolve("latest_reference")["source"]["page"] == 19
    client.delete("/api/files/"+body["target"]["id"]).raise_for_status()
    assert resolve("first_reference")["workspace_unavailable"]
    assert "source" not in resolve("latest_reference")
    login(1)
    assert not client.get(path, params=params).json()["items"]


def test_background_research_parallel_chat_and_cancel(reader, client):
    login, conversation, _ = reader
    path = conversation + "/turns"
    outline = dict(id=str(uuid4()), text="研究负载", engine="deeptutor", capability="deep_research")
    assert client.post(path, json={**outline, "config":{"background_research":True}}).status_code == 422
    client.post(path, json=outline).raise_for_status()
    rid, lease = outline["id"], str(uuid4())
    with sessions.begin() as db:
        db.execute(update(runs).where(runs.c.id == rid).values(state="running", lease=lease))
    agent_store.persist(rid, lease, "result", {"outline_preview":True, "topic":"负载",
        "sub_topics":[{"title":"反射"}], "research_config":{"depth":"quick"}, "response":""})
    agent_store.finish(rid, lease, "completed", answer="确认提纲")
    msg = client.get(conversation).json()["messages"][-1]
    assert msg["data"]["products"][0]["research_outline"]
    research = {**outline, "id":str(uuid4()), "research_from":msg["id"],
        "config":{"confirmed_outline":[{"title":"反射"}], "background_research":True}}
    result = client.post(path, json=research).raise_for_status().json()
    assert result["background_research"]
    chat = {"id":str(uuid4()), "text":"可以先解释一下吗"}
    client.post(path, json=chat).raise_for_status()
    current = client.get(conversation).json()
    assert current["active_run"]["id"] == chat["id"]
    assert current["research_run"]["id"] == research["id"]
    assert client.post(path, json={**chat, "id":str(uuid4())}).status_code == 409
    assert client.post(path, json={**research, "id":str(uuid4())}).status_code == 409
    assert client.post(path, json=research).status_code == 202
    login(1)
    assert client.get("/api/agent/runs/"+research["id"]).status_code == 404
    login(0)
    client.post("/api/agent/runs/"+research["id"]+"/cancel",json={"id":str(uuid4())}).raise_for_status()
    rid,lease = research["id"],str(uuid4())
    with sessions.begin() as db:
        db.execute(update(runs).where(runs.c.id == rid).values(state="running",lease=lease))
    asyncio.run(agent_worker.execute(rid,lease))
    assert client.get(conversation).json()["active_run"]["id"] == chat["id"]
    exercise_worker(chat["id"])
    second = {**research, "id":str(uuid4())}
    client.post(path, json=second).raise_for_status()
    exercise_worker(second["id"])
    client.post(path, json=second).raise_for_status()
    final = client.get(conversation).json()
    assert not final["active_run"] and not final["research_run"]
    assert len([m for m in final["messages"] if m["run_id"]==second["id"] and m["role"]=="assistant"])==1
    assert any(m["data"].get("research_state")=="cancelled" for m in final["messages"])

def test_region_and_neighbouring_ink_are_explicit_private_and_immutable(reader, client):
    login, conversation, body = reader
    selection = body["selection"]
    selection["ink"] = [dict(tool="pen", color="#227550", width=.015, points=[[.2,.2],[.7,.2]])]
    assert client.post(SNAPSHOTS, json=body).status_code == 422
    selection["page_context"] = True
    snap = client.post(SNAPSHOTS, json=body).raise_for_status().json()
    assert "ink" not in snap["selection"] and snap["ink_count"] == 1
    assert snap["selection"]["page_context"] is True
    selection["ink"][0]["points"][0][1] = -1
    assert client.post(SNAPSHOTS, json=body).status_code == 422
    selection["ink"][0]["points"][0][1] = .25
    changed = client.post(SNAPSHOTS, json=body).raise_for_status().json()
    assert snap["workspace_ref"] != changed["workspace_ref"]
    turn = dict(id=str(uuid4()), text="框里在讲什么？", workspace_ref=snap["workspace_ref"])
    assert client.post(conversation + "/turns", json=turn).status_code == 202
    run = exercise_worker(turn["id"])
    assert "品红框" in run["prompt"] and "LOAD_18" in run["prompt"]
    assert run["payload"]["source_info"]["selection"]["ink_count"] == 1
    page = Image.open(BytesIO(b64decode(run["images"][0]["image_url"].split(",")[1])))
    assert min(page.size) > 600
    assert "#227550" not in client.get(conversation).text
    history = client.get(conversation).json()["messages"]
    assert history[-1]["data"]["context"]["workspace"]["workspace_ref"] == snap["workspace_ref"]
    assert all(json.loads(line)["event"] != "workspace_action" for line in client.get(
        "/api/agent/runs/" + turn["id"] + "/events").raise_for_status().iter_lines())

def test_display_rect_and_pdf_rect_correspond_after_rotation(reader, client):
    login, conversation, body = reader
    body["selection"]["page_context"] = True
    original = client.post(SNAPSHOTS, json=body).raise_for_status().json()
    body["selection"].update(display_space=True, rects=[[.58,.03,.3,.5]])
    native = client.post(SNAPSHOTS, json=body).raise_for_status().json()
    assert native["rotation"] == 90 and "display_space" not in native["selection"]
    assert original["selection"]["text"] == native["selection"]["text"] == "LOAD_18"
    assert native["selection"]["rects"][0] == pytest.approx(original["selection"]["rects"][0])
