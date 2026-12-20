"""Offline regression cases for a student's explicit material and one continuing conversation."""
from datetime import datetime
from io import BytesIO
from uuid import uuid4

import pytest
from fastapi import HTTPException
from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from learning import agent_context, agent_store, chat_attachments, learning_tools, workspace
from learning.agent_schema import messages, runs
from learning.attachment_material import allocate_text, requested_pages
from learning.db import Asset
from learning.learning_intent import question_count, explicit_skill
from learning.schedule_intents import clear_schedule
from learning.study_skills import input_for


@pytest.fixture
def material(tmp_path, monkeypatch):
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        Asset.__table__.create(connection)
        runs.create(connection)
        messages.create(connection)
        connection.execute(text("create table library_documents(asset_id text, revision int, state text)"))
        connection.execute(text("create table library_pages(asset_id text, page int, body text)"))
    sessions = sessionmaker(engine)
    monkeypatch.setenv("FILE_ROOT", str(tmp_path))
    monkeypatch.setenv("ALAN_MATERIAL_CHARS", "96000")
    monkeypatch.setattr(chat_attachments, "sessions", sessions)
    monkeypatch.setattr(workspace, "runtime_owner", lambda *_: "student")

    def put(name, raw, owner="student", snapshot=False):
        key = str(uuid4())
        (tmp_path / key).write_bytes(raw)
        with sessions.begin() as db:
            db.add(Asset(id=key, owner=owner, name=name, size=len(raw), internal_snapshot=snapshot))
        return {"id": key, "name": name}

    yield put, sessions
    engine.dispose()


def lecture(pages):
    out = BytesIO()
    writer = PdfWriter()
    font = DictionaryObject({NameObject(k): NameObject(v) for k, v in
                             [("/Type", "/Font"), ("/Subtype", "/Type1"), ("/BaseFont", "/Helvetica")]})
    for line in pages:
        page = writer.add_blank_page(width=300, height=300)
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F"): font})})
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F 11 Tf 12 90 Td ({line}) Tj ET".encode()
                        if line else b"0 0 1 rg 80 80 140 140 re f")
        page[NameObject("/Contents")] = writer._add_object(stream)
    writer.write(out)
    return out.getvalue()


def attach(*files, query="给我讲一下这个课件", engine="qwenpaw", **kwargs):
    return chat_attachments.prepare_attachments({
        "owner": "student", "payload": {"attachments": list(files), **kwargs},
        "text": query, "engine": engine})


@pytest.mark.parametrize("indexed", [True, False])
def test_chapter_all_pages_or_immediate_question(material, indexed):
    put, sessions = material
    lines = [f"PAGE_{i}" for i in range(1, 35)]
    file = put("course.pdf", lecture(lines))
    if indexed:
        with sessions.begin() as db:
            db.execute(text("insert into library_documents values (:id,1,'ready')"), file)
            db.execute(text("insert into library_pages values (:id,:p,:t)"),
                       [dict(id=file["id"], p=i, t=line) for i, line in enumerate(lines, 1)])
    rows, images = attach(file)
    assert rows[0]["pages"] == 34 and not images
    assert [p["text"].strip() for p in rows[0]["excerpts"]] == lines
    prompt = chat_attachments.attachment_prompt(rows)
    assert all(line in prompt for line in lines) and file["id"] in prompt


def test_named_pages_win_before_sampling_and_keep_original_numbers():
    for q in ("第17、34页", "比较第17页和第34页", "pages 17 and 34", "第17页和最后一页"):
        assert requested_pages(q, 34) == {17, 34}
    assert requested_pages("第17—20页", 34) == {17, 18, 19, 20}
    assert requested_pages("第三十四页", 34) == {34}
    assert not requested_pages("第35页", 34)
    row = dict(requested_pages=[17, 34], excerpts=[dict(page=i, text="a"*900) for i in range(1,35)])
    allocate_text([row], 2000)
    assert row["truncated"] and {p["page"] for p in row["excerpts"]} >= {17, 34}
    assert sum(len(p["text"]) for p in row["excerpts"]) <= 2000


def test_trailing_diagram_is_a_real_image_or_reported_gap(material):
    put, _ = material
    file = put("drawing.pdf", lecture(["start", None]))
    rows, images = attach(file)
    assert rows[0]["images"] == [{"position": 1, "page": 2}]
    from base64 import b64decode
    data = b64decode(images[0]["image_url"].split(",")[1])
    with Image.open(BytesIO(data)) as bitmap:
        assert bitmap.getpixel((bitmap.width//2, bitmap.height//2)) == (0, 0, 255)
    rows, images = attach(file, engine="deeptutor")
    assert not images and rows[0]["unreadable_pages"] == [2]


def test_long_plain_material_is_continuable_and_bound_to_owner(material, monkeypatch):
    put, sessions = material
    content = "title\n    line\n" + "段" * 14000 + "TAIL"
    file = put("a.csv", content.encode())
    monkeypatch.setenv("ALAN_MATERIAL_CHARS", "100")
    row = attach(file)[0][0]
    assert row["truncated"] and row["text"].endswith("TAIL")
    with sessions() as db:
        one = workspace.tool_page(file["id"], None, db, 1, 0)["material"]
        two = workspace.tool_page(file["id"], None, db, 1, one["next_offset"])["material"]
        assert one["text"] + two["text"] == content and two["next_offset"] is None
    private = [put("a.csv", b"secret", owner="other"), put("b.csv", b"secret", snapshot=True)]
    rows, images = attach(*private)
    assert all(row.get("error") and "asset_id" not in row for row in rows) and not images
    with sessions() as db, pytest.raises(HTTPException) as exc:
        workspace.tool_page(private[0]["id"], None, db, 1, 0)
    assert exc.value.status_code == 404


def test_multifile_skill_uses_all_files_and_line_breaks(material):
    put, _ = material
    files = [put(f"{i}.md", ("# title\n    line\n" + "a"*6100 + f"MARK_{i}").encode()) for i in range(5)]
    rows, _ = attach(*files)
    data = input_for(None, {"payload":{"study_skill":"contrast", "attachments":files},
                            "attachment_context":rows, "text":"对照五份资料"})
    assert all(f"MARK_{i}" in data["material"] for i in range(5))
    assert "\n    line\n" in data["material"]


def test_photo_budget_is_order_independent_and_no_ocr_does_not_block_skills(material, monkeypatch):
    put, _ = material
    def unavailable(_):
        raise HTTPException(422, "no OCR")
    monkeypatch.setattr(chat_attachments, "photo_text", unavailable)
    stream = BytesIO()
    Image.new("RGB", (64, 64), "red").save(stream, "PNG")
    files = [put(f"{i}.png", stream.getvalue().ljust(i*1024**2, b"\0")) for i in (5,4,3)]
    for order in (files, files[::-1]):
        rows, images = attach(*order)
        assert [img["filename"] for img in images] == [file["name"] for file in order]
        assert len(images) == 3 and all(row.get("images") for row in rows)
    info = {"name": files[0]["name"], "asset_id":files[0]["id"], "photo_ocr":True}
    rows, images = attach(source_info=info, source={"asset_id":files[0]["id"]})
    data = input_for(None, {"text":"复习提纲", "payload":{"source_info":info, "study_skill":"review"},
                            "attachment_context":rows, "native_images":images})
    assert not data["general"] and len(data["images"]) == len(images) == 1


def test_paged_history_cannot_cross_conversations(material, monkeypatch):
    _, sessions = material
    monkeypatch.setattr(learning_tools, "authorize_agent_session",
                        lambda *_: {"subject":"student", "conversation_id":"mine"})
    monkeypatch.setattr(agent_context, "report_catalog", lambda *_: [])
    ids = [str(uuid4()) for _ in range(33)]
    long_text = "原问题" + "x"*16000 + "补充条件"
    with sessions.begin() as db:
        for i,key in enumerate(ids):
            db.execute(messages.insert().values(id=key, conversation_id="mine" if i<32 else "other",
                text=long_text if i == 0 else str(i), data={}, created=i, ordinal=i+1, role="user"))
    with sessions() as db:
        def read(**kwargs):
            request = learning_tools.ConversationRead(user_id="student",session_id="test",**kwargs)
            return learning_tools.current_agent_conversation(request, None, db)
        latest = read()
        prior = read(before=latest["next_before"])
        assert [m["id"] for m in prior["messages"] + latest["messages"]] == ids[:-1]
        assert prior["messages"][0]["text"].endswith("补充条件")
        block = read(message_id=ids[0])
        assert block["text"] + read(message_id=ids[0], offset=block["next_offset"])["text"] == long_text
        with pytest.raises(HTTPException) as exc:
            read(message_id=ids[-1])
        assert exc.value.status_code == 404


def test_preserve_original_task():
    assert question_count("出十二道选择题") == 12
    assert question_count("出二十一道选择题") == 21
    assert explicit_skill("检查实验数据，求 y 的均值。") is None
    assert explicit_skill("分析实验数据，请计算最小二乘直线的斜率和截距。") is None
    assert explicit_skill("请生成一张思维导图，再做一份复习提纲") is None
    assert explicit_skill("核对《光学实验12组.csv》里的实验数据") == "lab"
    now = datetime(2026, 12, 17, 14)
    assert clear_schedule("明晚八点不要提醒我复习", now).kind == "clarify"
    assert clear_schedule("明晚八点提醒我不要迟到", now).kind == "remind"


def test_preparation_receipt_contains_counts_only(material, monkeypatch):
    put, sessions = material
    monkeypatch.setattr(agent_store, "sessions", sessions)
    file = put("lecture.pdf", lecture(["content", "tail"]))
    rows, _ = attach(file)
    with sessions.begin() as db:
        db.execute(runs.insert().values(id="turn", conversation_id="mine", text="test", engine="qwenpaw",
            capability="chat", owner="student", state="running", lease="me", lease_until=1, payload={},
            created=1, updated=1, fingerprint="demo", native_seq=0, dispatched=False, attempts=0,
            answer="", error="", cancel_requested=False))
        db.execute(messages.insert().values(id="user", run_id="turn", conversation_id="mine", ordinal=1,
            role="user", text="test", data={"files":[file], "context":{"course":"A"}}, created=1))
    labels = chat_attachments.preparation_labels(rows)
    with pytest.raises(agent_store.LeaseLost):
        agent_store.persist("turn", "expired", attachment_labels=labels)
    agent_store.persist("turn", "me", attachment_labels=labels)
    with sessions() as db:
        data = db.scalar(messages.select().with_only_columns(messages.c.data))
        assert data == {"context":{"course":"A"}, "files":[{**file,"preparation":"正文 2/2 页 · 未附页图"}]}


def test_large_request_preserves_count_in_chat_and_flashcards(material):
    from learning.agent_api import TurnInput
    from learning.study_chat import route
    from learning.study_skills import Flashcards
    put, sessions = material
    attachment = put("lesson.txt", b"example")
    request = TurnInput(id=uuid4(), text="出十二道选择题", config={"auto_route":True},
                        attachment_ids=[attachment["id"]])
    with sessions() as db:
        routed, fields = route(db, "student", str(uuid4()), request)
    assert not fields and routed.engine == "qwenpaw" and routed.text == request.text
    assert len(Flashcards(cards=[dict(front=f"Q{i}",back=f"A{i}") for i in range(20)]).cards) == 20


def test_chapter_reaches_native_request_from_reader(material, monkeypatch):
    """Capture the serialized client request locally without calling a provider."""
    import asyncio
    import json
    from unittest.mock import MagicMock
    import httpx
    from learning import agent_memory, agent_native, agent_worker, planning_tools, study_pages

    put, sessions = material
    lines = [f"PAGE_{i}_END" for i in range(1, 35)]
    lines[9] = None
    file = put("chapter.pdf", lecture(lines))
    source = workspace.Source(asset_id=file["id"], page=17)
    with sessions() as db:
        info = workspace.resolve(db, "student", source, whole_document=True)
    run = dict(owner="student", conversation_id=str(uuid4()), id=str(uuid4()), engine="qwenpaw",
               text="给我讲一下这个课件", capability="chat", course_learning=None,
               payload={"source":source.model_dump(mode="json"), "source_info":info, "material_scope":"material"})
    run["attachment_context"], run["native_images"] = chat_attachments.prepare_attachments(run)
    mocked = MagicMock()
    mocked.return_value.__enter__.return_value.execute.return_value.mappings.return_value.all.return_value = []
    monkeypatch.setattr(agent_worker, "sessions", mocked)
    for module, name in [(study_pages,"question_sources"), (agent_context,"report_catalog"),
                         (agent_memory,"saved_profile"), (planning_tools,"requested_exam_result"),
                         (learning_tools,"previous_class_marks")]:
        monkeypatch.setattr(module, name, lambda *_: None)
    ref = {"origin":"https://example.invalid", "agent_id":"default", "user_id":"student",
           "session_id":"demo", "synced_order":0}
    prompt = agent_worker.prompt_for(run, ref)
    seen = []

    def receive(request):
        seen.extend(json.loads(request.content)["input"][0]["content"])
        return httpx.Response(200, text='data: {"status":"completed","output":[]}\n\n')

    async def capture():
        async with httpx.AsyncClient(transport=httpx.MockTransport(receive), base_url=ref["origin"]) as client:
            monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client)
            adapter = agent_native.QwenPaw(ref)
            async for event in adapter.stream(run, prompt, False):
                if event["kind"] == "admitted":
                    break

    asyncio.run(capture())
    assert [block["type"] for block in seen] == ["text", "image"]
    assert all(line in seen[0]["text"] for line in lines if line)
    assert seen[0]["text"].endswith(run["text"]) and "p.10" in seen[1]["filename"]
