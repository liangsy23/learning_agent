"""Isolated synthetic WAV lifecycle, owner boundaries and reversible note removal."""
import hashlib
from io import BytesIO
from uuid import uuid4
import wave
from zipfile import ZipFile

from fastapi.testclient import TestClient
from sqlalchemy import select
from learning.db import User, Binding, sessions
from learning.auth import digest
from learning.main import app
from learning import classroom, workspace


def login(c, accounts, i=0):
    names, password = accounts
    c.post("/api/login", json={"name": names[i], "password": password}).raise_for_status()


def test_audio_lifecycle(accounts):
    c = TestClient(app, base_url="https://testserver", headers={"X-Learning-Client": "1"})
    login(c, accounts)
    base = "/api/classroom"
    c.post(base + "/schedule", json={"term": "春", "course": "同名课",
        "starts": "2026-09-01T08:00:00+08:00", "ends": "2026-09-01T09:35:00+08:00",
        "first_week": 1, "weeks": 2}).raise_for_status()
    rows = c.get(base + "/lessons").json()
    course = base + "/courses/" + rows[0]["course_id"]
    style = {"category": "人文", "cover": "history"}
    c.put(course + "/style", json=style).raise_for_status()
    assert c.get(base + "/courses").json()[0]["cover"] == "history"
    output = BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        wav.writeframes(bytes(32000))
    raw = output.getvalue()
    checksum = hashlib.sha256(raw).hexdigest()
    for lesson in rows:
        key = str(uuid4())
        rec = base + "/recordings/" + key
        meta = {"lesson_id": lesson["id"], "size": len(raw), "sha256": checksum, "marks_ms": [123]}
        c.put(rec, json=meta).raise_for_status()
        c.put(rec + "/chunk?offset=0", content=raw[:100]).raise_for_status()
        assert c.delete(course).status_code == 409
        assert c.put(rec, json=meta).json()["received"] == 100
        c.put(rec + "/chunk?offset=100", content=raw[100:]).raise_for_status()
        assert c.get(rec + "/verify").json()["sha256"] == checksum
    assert len(rows) == 2
    with ZipFile(BytesIO(c.get(course + "/audio.zip").content)) as archive:
        assert len(archive.namelist()) == 2
        assert all(archive.read(n) == raw for n in archive.namelist())
    login(c, accounts, 1)
    assert c.get(rec + "/verify").status_code == 404
    assert c.put(course + "/style", json=style).status_code == 404
    assert c.get(course + "/audio.zip").status_code == 404
    assert c.post(rec + "/archive").status_code == 404
    login(c, accounts)
    assert c.delete(rec, params={"confirm": key}).status_code == 409
    c.post(rec + "/marks", json={"offset_ms": 890}).raise_for_status()
    def record():
        return next(r for r in c.get(base + "/recordings").json() if r["id"] == key)
    assert record()["marks_ms"] == [123, 890]
    # Failure before and after transcript persistence must restart at different stages.
    table = classroom.recordings
    with sessions.begin() as db:
        db.execute(table.update().where(table.c.id == key).values(status="failed", segments=None))
    assert c.post(rec + "/process").json()["status"] == "queued"
    transcript = [{"start_ms": 0, "end_ms": 900, "text": "已转写的内容"}]
    with sessions.begin() as db:
        db.execute(table.update().where(table.c.id == key).values(status="failed", segments=transcript))
    assert c.post(rec + "/process").json()["status"] == "transcribed"
    assert record()["segments"] == transcript and c.get(rec + "/audio").content == raw
    c.delete(rec + "/marks/890").raise_for_status()
    assert record()["marks_ms"] == [123]
    path = classroom.audio / key
    path.unlink()
    # An unexpected loss must still fail loudly. Intentional offload keeps citations.
    assert c.get(course + "/audio.zip").status_code == 409
    marker = classroom.audio / (key + ".released")
    marker.write_text(checksum, encoding="ascii")
    assert record()["audio_released"] and not record()["audio_available"]
    assert record()["segments"] == transcript and record()["marks_ms"] == [123]
    with ZipFile(BytesIO(c.get(course + "/audio.zip").content)) as archive:
        assert len([p for p in archive.namelist() if p.endswith(".wav")]) == 1
        assert "已按要求移除" in archive.read("未包含的课堂原声.txt").decode()
    marker.unlink()
    path.write_bytes(raw)
    c.post(rec + "/archive").raise_for_status()
    assert record()["archived"] and c.get(rec + "/audio").content == raw
    c.delete(course).raise_for_status()
    assert all(r["archived"] for r in c.get(base + "/recordings").json())
    assert c.delete(rec).status_code == 409
    path = classroom.audio / key
    path.write_bytes(bytes(len(raw)))
    assert c.get(rec + "/verify").status_code == 409
    path.unlink()
    assert c.get(rec + "/audio").status_code == 410
    assert record()["audio_available"] is False
    path.write_bytes(raw)
    c.delete(rec, params={"confirm": key}).raise_for_status()
    assert not path.exists()
    assert c.get(rec + "/audio").status_code == 404
    assert len(c.get(base + "/recordings").json()) == 1


def test_reversible_notes(accounts, monkeypatch):
    names, _ = accounts
    with sessions.begin() as db:
        for name in names:
            owner = db.scalar(select(User.id).where(User.name == name))
            db.add(Binding(owner=owner, qwenpaw=name, deeptutor=name, tool_digest=digest(uuid4().hex)))
    doc = {"revision": 0, "id": str(uuid4())}
    def remote(method, url, **kwargs):
        assert method != "DELETE"
        if method == "GET" and url.endswith("/documents"):
            return {"documents": [doc] if "title" in doc else []}
        if method == "PUT":
            doc["revision"] += 1
        if method in ("POST", "PUT"):
            doc.update(kwargs["json"])
        return doc.copy()
    monkeypatch.setattr(workspace, "upstream", remote)
    c = TestClient(app, base_url="https://testserver", headers={"X-Learning-Client": "1"})
    login(c, accounts)
    term = c.post("/api/classroom/terms", json={"name": "春"}).json()
    course = c.post("/api/classroom/courses", json={"term_id": term["id"], "name": "阅读"}).json()
    root = "/api/workspace/notes"
    body = dict(id=str(uuid4()), title="理解", content="第一版", source={"course_id": course["id"]})
    first = c.post(root, json=body).json()
    path = root + "/" + body["id"]
    saved = c.put(path, json=dict(title="理解", content="第二版", revision=first["revision"])).json()
    assert c.delete(path, params={"expected_revision": first["revision"]}).status_code == 409
    assert c.delete(path).status_code == 204
    assert c.get(path).status_code == 404 and c.get(root).json() == []
    assert c.post(root, json=body).status_code == 409
    login(c, accounts, 1)
    assert c.post(path + "/undelete").status_code == 404
    login(c, accounts)
    assert c.get("/api/workspace/note-trash").json()[0]["id"] == body["id"]
    assert c.post(path + "/undelete").json() == saved
    assert c.get(path + "/history/1").json()["content"] == first["content"]
    assert c.get("/api/workspace/note-trash").json() == []
    stale = dict(title="并发", content="迟到的一稿", revision=first["revision"])
    assert c.put(path, json=stale).status_code == 409
    restore = {"revision": 1, "expected_revision": first["revision"]}
    assert c.post(path + "/restore", json=restore).status_code == 409
    assert c.get(path).json() == saved
    result = c.post(path + "/restore", json={**restore, "expected_revision": saved["revision"]})
    assert result.json()["content"] == "第一版"
    assert c.get(path + "/history/2").json()["content"] == "第二版"


def test_original_page_tool_note_receipt_and_stale_undo(accounts, monkeypatch):
    import json
    from learning import agent_store
    from learning.assistant_api import extract_turn_artifacts
    from test_practice_chat import start
    from test_workspace_context import course_pdf

    # Use the same ASGI process as the isolated document/reader adapter below.
    client = TestClient(app, base_url="https://testserver", headers={"X-Learning-Client": "1"})
    login(client, accounts)
    owner = client.get("/api/me").raise_for_status().json()["id"]
    conversation = "/api/agent/conversations/" + client.post("/api/agent/conversations", json={}).raise_for_status().json()["id"]
    ticket = uuid4().hex
    with sessions.begin() as db:
        db.add(Binding(owner=owner, qwenpaw="http://127.0.0.1:1/chat/"+owner,
                       deeptutor="http://127.0.0.1:1/research/"+owner, tool_digest=digest(ticket)))
    asset = client.post("/api/files?name=lecture.pdf", content=course_pdf()).raise_for_status().json()["id"]
    revision = client.get("/api/workspace/materials/"+asset+"/revision").raise_for_status().json()["revision"]
    body = {"view_id":"lesson", "focus_epoch":5, "target":{"kind":"material","id":asset,"page":18,"revision":revision},
            "selection":{"kind":"text","text":"LOAD_18"}}
    doc = {"revision": 0, "id": str(uuid4())}
    def remote(method, url, **kwargs):
        if method == "POST" and url.endswith("/materials"):
            return {"material_id": "lecture", "unit_count": 19, "unit": "page"}
        if "/units/" in url:
            return {"text": "LOAD_" + url.split("/")[-1]}
        if url.endswith("/annotations"):
            return []
        if method == "GET" and url.endswith("/documents"):
            return {"documents": []}
        if method == "PUT":
            doc["revision"] += 1
        if method in ("POST", "PUT"):
            doc.update(kwargs["json"])
        return doc.copy()
    monkeypatch.setattr(workspace, "upstream", remote)
    ref = client.post("/api/workspace/context-snapshots", json=body).raise_for_status().json()["workspace_ref"]
    rid, lease, _ = start(client, "把结论记在这页", conversation.rsplit("/", 1)[-1], workspace_ref=ref)
    agent_store.persist(rid, lease, dispatched=True)
    _, session = agent_store.load_execution(rid, lease)
    client.put("/api/workspace/reading-state", json={"source": {
        "asset_id": body["target"]["id"], "page": 19}, "position": 300}).raise_for_status()
    def save():
        reply = client.post("/internal/runtime/workspace/notes",
            headers={"Authorization": "Bearer " + ticket}, json={"title": "本页结论", "content": "这段结论",
            "session": {"user_id": owner, "session_id": session["session_id"], "channel": "console"}})
        return reply.raise_for_status().json()["note"]
    saved = save()
    assert saved["created"] and saved["source"]["page"] == 18 and saved["source"]["snapshot_id"] == ref
    repeat = save()
    assert not repeat["created"] and repeat["id"] == saved["id"]
    def event(name, note):
        return {"name": name, "state": "success", "output": json.dumps({"note": note})}
    for item in (event("learning_edit_note", saved), event("learning_create_note", repeat)):
        _, records = extract_turn_artifacts({"content": [{"data": item}]})
        assert not records[0].get("created")
    agent_store.persist(rid, lease, "tool", event("learning_create_note", saved))
    agent_store.finish(rid, lease, "completed", answer="已记在原页。")
    receipt = client.get(conversation).json()["messages"][-1]["data"]["receipts"][0]
    assert receipt["created"] and receipt["page"] == 18 and receipt["revision"] == 1
    path = "/api/workspace/notes/" + receipt["note_id"]
    undo = path + "?expected_revision=" + str(receipt["revision"])
    client.delete(undo).raise_for_status()
    assert client.get(path).status_code == 404
    client.post(path + "/undelete").raise_for_status()
    client.put(path, json={"title": saved["title"], "content": "后来自己补充", "revision": 1}).raise_for_status()
    assert client.delete(undo).status_code == 409
    assert client.get(path).json()["content"] == "后来自己补充"


def test_course_products(accounts):
    client = TestClient(app, base_url="https://testserver", headers={"X-Learning-Client": "1"})
    from datetime import datetime, timezone
    from learning.workbook_sync import books

    login(client, accounts)
    owner = client.get("/api/me").json()["id"]
    cid = client.post("/api/agent/conversations", json={}).raise_for_status().json()["id"]
    client.post("/api/classroom/schedule", json={"term": "春", "course": "微波",
        "starts": "2026-09-01T08:00:00+08:00", "ends": "2026-09-01T09:35:00+08:00",
        "first_week": 1, "weeks": 1}).raise_for_status()
    course = client.get("/api/classroom/lessons").json()[0]["course_id"]
    url = "/api/classroom/courses/" + course + "/products"
    wave = {"id": str(uuid4()), "conversation_id": cid, "course_id": course, "topic": "第三题",
            "state": {"kind": "wave", "z0": 50, "zl": 25, "voltage": 3, "phase": .74}}
    saved = client.post("/api/workspace/methods/waves", json=wave).raise_for_status().json()
    assert saved["course_id"] == course and saved["topic"] == "第三题"
    assert "placement" not in saved["state"]
    with sessions.begin() as db:
        from learning.agent_schema import runs, messages
        for report_course in (course, None):
            run_id = str(uuid4())
            db.execute(runs.insert().values(id=run_id, owner=owner, conversation_id=cid,
                engine="deeptutor", capability="deep_research", text="测试研究",
                payload={"source": {"course_id": report_course}, "research_topic": "第5题" if report_course else "其他研究"},
                fingerprint="0"*64, state="completed", created=1000, updated=1001, native_seq=0,
                dispatched=True, attempts=1, answer="第5题报告", error="", cancel_requested=False, lease_until=0))
            db.execute(messages.insert().values(id=str(uuid4()), conversation_id=cid, run_id=run_id,
                role="assistant", text="第5题报告", data={}, created=1001))
        for book_course in (course, None):
            db.execute(books.insert().values(owner=owner, id=str(uuid4()), name="课后题", revision=1,
                       updated=datetime.now(timezone.utc),
                       content={"courseId": book_course, "assignment": {"number": "第4题"}}))
    products = client.get(url).raise_for_status().json()
    assert {row["title"] for row in products} == {"第三题", "第4题 · 课后题", "第5题"}
    assert all(isinstance(row["updated"], int) for row in products)
    login(client, accounts, 1)
    assert client.get(url).status_code == 404


def test_annotation_and_passage_roundtrip(accounts, monkeypatch):
    from test_workspace_context import course_pdf
    marks = {}
    doc = {"revision": 0, "id": str(uuid4())}
    def remote(method, url, **kwargs):
        if method == "POST" and url.endswith("/materials"):
            return {"material_id": "lecture", "unit_count": 19, "unit": "page"}
        if "/units/" in url:
            return {"text": "LOAD_" + url.split("/")[-1]}
        if "/annotations" in url:
            if method == "GET":
                return list(marks.values())
            if method == "DELETE":
                return marks.pop(url.split("/")[-1])
            item = kwargs["json"]
            marks[item["annotation_id"]] = item
            return item
        if method == "GET" and url.endswith("/documents"):
            return {"documents": []}
        if method == "PUT":
            doc["revision"] += 1
        if method in ("POST", "PUT"):
            doc.update(kwargs["json"])
        return doc.copy()

    monkeypatch.setattr(workspace, "upstream", remote)
    c = TestClient(app, base_url="https://testserver", headers={"X-Learning-Client": "1"})
    login(c, accounts)
    owner = c.get("/api/me").json()["id"]
    with sessions.begin() as db:
        db.add(Binding(owner=owner, qwenpaw=owner, deeptutor=owner, tool_digest=digest(uuid4().hex)))
    asset = c.post("/api/files?name=lecture.pdf", content=course_pdf()).raise_for_status().json()["id"]
    root = "/api/workspace/materials/" + asset
    page = root + "?page=18&annotation_only=true"
    get = lambda: c.get(page).raise_for_status().json()
    empty = get()
    assert "previous_annotation" not in empty
    def save(body, text):
        return c.put("/api/workspace/annotation", json={"asset_id": asset, "page": 18, "content": text,
                  "version": body["annotation_version"]})
    save(empty, "自己的原意").raise_for_status()
    first = get()
    save(first, "自己的原意，补充结论").raise_for_status()
    assert save(first, "另一端同页写入").status_code == 409
    saved = get()
    assert saved["previous_annotation"] == "自己的原意"
    assert "previous_annotation" not in c.get(root + "?page=19&annotation_only=true").json()
    save(saved, saved["previous_annotation"]).raise_for_status()
    assert get()["annotation"] == "自己的原意"
    assert save(saved, "撤销迟到，不能覆盖").status_code == 409
    payload = {"view_id": "lesson", "focus_epoch": 5, "target": {"kind": "material", "id": asset,
        "page": 18, "revision": c.get(root + "/revision").json()["revision"]},
        "selection": {"kind": "text", "text": "LOAD_18"}}
    snapshot = c.post("/api/workspace/context-snapshots", json=payload).raise_for_status().json()
    locator = {"asset_id": asset, "page": 18}
    new_note = {"source": locator, "snapshot_id": snapshot["workspace_ref"],
                "content": "LOAD_18", "title": "第18页摘录", "id": str(uuid4())}
    mismatch = {**new_note, "source": {**locator, "page": 19}}
    assert c.post("/api/workspace/notes", json=mismatch).status_code == 409
    note = c.post("/api/workspace/notes", json=new_note).raise_for_status().json()
    assert note["source"]["snapshot_id"] == snapshot["workspace_ref"]
    assert c.get(root + "/highlights").json() == []
    mark = root + "/highlights/" + str(uuid4())
    c.put(mark, json={"page": 18, "quote": "LOAD_18", "note": "重点",
                      "rects": [[.01, .07, .08, .19]]}).raise_for_status()
    assert get()["highlights"][0]["note"] == "重点"
    c.delete(mark).raise_for_status()
    assert get()["highlights"] == []
    login(c, accounts, 1)
    assert c.get(page).status_code == 404
    login(c, accounts)
    c.delete("/api/files/" + asset).raise_for_status()
