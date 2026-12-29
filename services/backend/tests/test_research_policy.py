from learning.research_policy import RESEARCH_EVIDENCE_POLICY


def test_confirmed_native_research_keeps_service_rules_out_of_the_user_topic():
    from learning.agent_worker import prompt_for
    topic = '只研究这两个已确认的方向，不扩展主题。'
    prompt = prompt_for({'capability': 'deep_research', 'payload': {'research_topic': topic}}, {})
    assert prompt == topic
    assert RESEARCH_EVIDENCE_POLICY not in prompt


def test_initial_research_keeps_own_selected_material_without_loading_chat_profile():
    from learning.agent_worker import prompt_for
    prompt = prompt_for({'capability': 'deep_research', 'text': '研究所选讲义的测量方法',
        'payload': {'source_info': {'title': '当前讲义', 'page': 2}}}, {})
    assert prompt.startswith('研究所选讲义的测量方法')
    assert '当前讲义' in prompt
    assert RESEARCH_EVIDENCE_POLICY not in prompt


def test_confirming_outline_preserves_its_original_material_and_accepted_clarification(accounts,client):
    from types import SimpleNamespace
    from uuid import uuid4
    from sqlalchemy import select
    from learning.agent_api import TurnInput, send_turn
    from learning.agent_schema import commands, runs
    from learning.agent_store import append_message, create_conversation, enqueue
    from learning.classroom_schema import courses, terms
    from learning.db import Binding, User, sessions

    names, _ = accounts
    cid, term, course, preview_id, message_id = [str(uuid4()) for _ in range(5)]
    original = "课堂原文：A17 第 2 页，上限是供电减去 0.20 V。"
    with sessions.begin() as db:
        owner = db.scalar(select(User.id).where(User.name == names[0]))
        db.add(Binding(owner=owner, deeptutor="http://dt-" + owner, qwenpaw="http://qp-" + owner, tool_digest=str(uuid4())))
        db.execute(terms.insert().values(id=term, owner=owner, name="测试学期"))
        db.execute(courses.insert().values(id=course, owner=owner, term_id=term, name="实验课"))
        create_conversation(db, owner, cid, "实验选型")
        enqueue(db, owner, cid, preview_id, original, "deeptutor", "deep_research",
                {"source": {"course_id": course}, "material_scope": "material"})
        for state, text in (("accepted", "温度 25 °C"), ("rejected", "未接受的条件")):
            db.execute(commands.insert().values(id=str(uuid4()), run_id=preview_id, kind="reply",
                                                data={"text": text}, state=state, created=1))
        append_message(db, cid, message_id, "assistant", "提纲",
                       {"products": [{"research_outline": {"topic": "两个器件的粗略概括"}}]}, run=preview_id)
        db.execute(runs.update().where(runs.c.id == preview_id).values(state="completed"))
    with sessions() as db:
        request = TurnInput(id=uuid4(), text="按这个范围开始研究", engine="deeptutor", capability="deep_research",
                            research_from=message_id, config={"confirmed_outline": [{"title": "手册边界"}]})
        send_turn(cid, request, SimpleNamespace(id=owner), db)
        result = db.scalar(select(runs.c.payload).where(runs.c.id == str(request.id)))
        assert original in result["research_topic"] and "温度 25 °C" in result["research_topic"]
        assert "未接受的条件" not in result["research_topic"]
        assert result["source"]["course_id"] == course and result["material_scope"] == "material"
    client.post("/api/login",json={"name":names[0],"password":accounts[1]}).raise_for_status()
    path="/api/workspace/continuations"
    def current():
        tasks=[row for row in client.get(path).raise_for_status().json() if row["kind"]=="research"]
        assert len(tasks)==1
        return tasks[0]
    job=current()
    assert job["run"]==str(request.id) and job["state"]=="queued"
    client.post(path+"/"+job["key"], json={"op":"cancel"}).raise_for_status()
    assert current()["state"] in {"cancelling","cancelled"}
    with sessions.begin() as db:
        db.execute(runs.update().where(runs.c.id==str(request.id)).values(state="failed"))
    client.post(path+"/"+job["key"], json={"op":"retry"}).raise_for_status()
    assert current()["run"]!=job["run"] and current()["state"]=="queued"
