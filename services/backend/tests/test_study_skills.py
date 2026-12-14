"""Ordinary chat and activity history must agree about the same learning object."""
from uuid import uuid4

from fastapi import HTTPException
import pytest

from learning import agent_store as store, practice, study_chat, study_skills as skills
from learning.agent_api import TurnInput
from learning.db import sessions
from learning.desktop_schema import note_revisions
from learning.learning_intent import explicit_skill
from learning.study_lab import audit_csv
from learning.workspace_schema import activities, notes
from test_practice_chat import API, ITEMS, start, student, issue
from test_practice_protocol import PAIR, final

MATERIAL = "信道容量为 1 - H(p)。当 p 等于 1 时，输出总是逐位翻转。"
E1 = {"start": "信道容量", "relation": "等于", "end": "1 - H(p)", "evidence": "信道容量为1-H(p)。", "why": "注意括号。"}
E2 = {"start": "p=1", "relation": "导致", "end": "逐位翻转", "evidence": "当 p 等于 1 时，输出总是逐位翻转。", "why": "可逆。"}
GRAPH = {"focus": "p=1", "edges": [E1, E2]}


@pytest.mark.parametrize("kind,text", [
    ("graph", "帮我把这章画成概念图。"), ("graph", "把信道编码整理为知识图谱"),
    ("layers", "由浅入深讲一下这个定理"), ("socratic", "先别给答案，一步步引导我。"),
    ("socratic", "别直接告诉我，用苏格拉底式提问引导我。"),
    ("socratic", "先不要给我结论，一步步引导我。"),
    ("flashcards", "不用分三层讲这个概念，帮我做记忆卡。"),
    (None, "只是举例，给我画张图谱。"), (None, "比如说，帮我做记忆卡。"),
    (None, "给我画一张图谱，不用了。"), (None, "别直接告诉我，也不要引导我。"),
    (None, "不要分三层讲这个定理。"), (None, "先别直接告诉我，也别用苏格拉底式提问引导我。"),
    ("flashcards", "整理成记忆卡，地铁上背"), ("review", "明早考试，给我一份复习提纲"),
    ("contrast", "两个概念我老是分不清"), ("lab", "看看我的实验数据有异常值吗"),
    (None, "暂时不用帮我画知识图谱。"), (None, "你会不会做闪卡？"),
    (None, "原文：请把这段话整理为复习提纲"), (None, "你觉得这个知识图谱怎么读？"),
    (None, "翻译「给我画知识图谱」"), (None, "可以做一份复习提纲吗？"),
    (None, "先别生成复习提纲，先说一下定义。"),
    ("graph", "请画知识图谱，先别给我出题。"),
    ("flashcards", "不用画图谱。只做记忆卡，方便路上背。"),
    ("review", "只给我复习提纲，不要考我。"),
    (None, "暂时不要给我做记忆卡，先聊聊怎么学。"),
    (None, "帮我做知识图谱，算了，别画图谱。"),
])
def test_minimum_surprising_action(kind, text):
    assert explicit_skill(text) == kind


def test_graph_checks_original_span_and_preserves_all_usable_edges():
    invalid = {**E2, "start": "错误", "evidence": "当 p 等于 0 时，输出总是逐位翻转。"}
    model = skills.Graph(edges=[E1, E2, invalid, {**E1, "relation": "相关"}, {**E2, "end": "p=1"}, E1],
                         focus="不存在")
    projected = skills.verify_product("graph", model.model_dump(), MATERIAL)
    assert projected["focus"] == E1["start"] and projected["omitted"] == 1
    assert [e["evidence"] for e in projected["edges"]] == ["信道容量为 1 - H(p)。", E2["evidence"]]
    assert skills.quote_from("长度 L² = 5", "长度L2=5") == ""
    with pytest.raises(HTTPException):
        skills.verify_product("graph", {"edges": [invalid]}, MATERIAL)
    general = skills.verify_product("graph", GRAPH, "", general=True)
    assert general["basis"] == "general" and all(not e["evidence"] for e in general["edges"])


def test_draft_graph_does_not_publish_a_sentence_in_the_arrow():
    from learning.study_review import present
    malformed = dict(start="实随机过程", relation="二阶矩须有限", end="广义平稳的前提")
    ok = dict(start="广义平稳", relation="要求", end="二阶矩有限")
    reverse = dict(start="二阶矩有限", relation="是", end="广义平稳的必要条件")
    source = dict(edges=[malformed, ok, reverse], omitted=2, focus="实随机过程")
    repeated = dict(start="广义平稳过程", relation="自相关函数只与时间差有关", end="广义平稳过程的自相关函数")
    mathematical = dict(start="信道容量", relation="当 p = 0.5 时等于", end="0 比特/次")
    assert list(skills.broken_links([repeated, mathematical])) == [0]
    fixed = present("graph", source)
    assert fixed == dict(edges=[ok, reverse], omitted=3, focus="广义平稳")
    assert len(source["edges"]) == 3
    with pytest.raises(ValueError):
        present("graph", dict(edges=[malformed]))
    condition = dict(start="触发器", relation="其他时刻若异步端无效", end="Q 保持不变")
    repeated_exception = dict(start="触发器", relation="反例是", end="另一个器件")
    assert present("graph", dict(edges=[condition, repeated_exception], version=2))["edges"] == [condition]


def test_one_relation_gets_three_choices_but_regular_quizzes_still_accept_four():
    quiz = dict(question="变量取什么值？", options=["零", "一", "二", "三"], correct=3, explanation="代入后是三。")
    assert skills.Quiz(**quiz).correct == 3
    with pytest.raises(ValueError):
        skills.RelationQuiz(**quiz)
    with pytest.raises(ValueError):
        skills.RelationQuiz(**{**quiz, "options": quiz["options"][:3]})
    result = skills.RelationQuiz(**{**quiz, "options": quiz["options"][1:], "correct": 2})
    assert result.options[result.correct] == "三"


def test_short_map_uses_one_subject_and_validates_evidence_before_publication():
    text = "正方形一定是矩形，四条边长度相同。"
    fact = dict(node="矩形", relation="一定是", evidence="正方形一定是矩形", why="四个角都是直角。")
    other = dict(node="四边等长", relation="满足", evidence="四条边长度相同", why="四边等长是必要条件。")
    invalid = {**other, "node": "不存在的结论", "evidence": "没有这句原文"}
    draft = dict(focus="正方形", branches=[fact, other, invalid, other, {**other, "node": "正方形"}])
    result = skills.verify_product("graph", draft, text)
    assert result["version"] == 2 and result["omitted"] == 3
    first, second = result["edges"]
    assert first["start"] == second["start"] == result["focus"]
    assert first["end"] == fact["node"] and second["end"] == other["node"]
    with pytest.raises(HTTPException):
        skills.verify_product("graph", {**draft, "branches": [invalid]}, text)


def test_checker_can_remove_a_reversed_claim_without_rewriting_other_facts(monkeypatch):
    from learning import study_review
    text = "正方形一定是矩形。矩形四个角都是直角。"
    wrong = dict(node="正方形", relation="一定是", evidence="正方形一定是矩形。", why="方向写反了。")
    right = dict(node="四个直角", relation="有", evidence="矩形四个角都是直角。", why="矩形角度相等。")
    draft = dict(focus="矩形", branches=[wrong, right])

    def checker(origin, owner, session, prompt, schema, trigger, **kwargs):
        assert "矩形一定是正方形" in prompt and kwargs.get("session_thinking") == "off"
        checks = [dict(fact="正方形都是矩形", scope="对应", verdict="方向错误"),
                  dict(fact="矩形有四个直角", scope="对应", verdict="通过")]
        with pytest.raises(ValueError):
            schema(checks=checks[:1])
        with pytest.raises(ValueError):
            schema(checks=checks, replacement=draft)
        return schema(checks=checks)

    monkeypatch.setattr(study_review, "generate", checker)
    candidate = skills.verify_product("graph", draft, text)
    revised = study_review.inspect("local", "me", "graph", text, candidate)
    assert revised["omitted"] == 1 and revised["edges"] == candidate["edges"][1:]
    assert len(candidate["edges"]) == 2
    with pytest.raises(ValueError):
        study_review.present("graph", candidate, [0, 1])


def test_graph_example_cannot_inherit_an_incompatible_hypothesis(monkeypatch):
    from learning import study_review
    claim = "可导函数在区间内部取得极值时导数等于零。"
    example = "三次函数在原点两侧都单调递增。"
    draft = dict(focus="可导函数在区间内部取得极值", branches=[
        dict(node="导数等于零", relation="时满足", evidence=claim, why="这是必要条件。"),
        dict(node="单调递增", relation="可能两侧都", evidence=example, why="原点是驻点，但没有极值。"),
    ])
    source = claim + "驻点未必是极值点。例如" + example
    candidate = skills.verify_product("graph", draft, source)

    def checker(origin, owner, session, prompt, schema, trigger, **kwargs):
        assert "共同主语" in prompt and example in prompt
        # The quoted fact and the explanation can both be true, even if this
        # is a counterexample to the *subject* selected by the first call.
        return schema(checks=[
            dict(fact=claim, scope="对应", verdict="通过"),
            dict(fact=example, scope="条件不符", verdict="通过"),
        ])

    monkeypatch.setattr(study_review, "generate", checker)
    result = study_review.inspect("local", "me", "graph", source, candidate)
    assert result["edges"] == candidate["edges"][:1] and result["omitted"] == 1
    assert "fact" not in str(result) and "scope" not in str(result)


def test_short_and_long_map_contracts_keep_distinct_topics_available(monkeypatch):
    from learning import study
    import httpx

    def load(*args, **kwargs):
        return httpx.Response(200, request=httpx.Request("GET", "http://local"),
                              json={"content": "提取关系", "enabled": True})

    seen = []

    def generate(origin, owner, session, prompt, schema, trigger, **kwargs):
        seen.append(schema)
        if schema == skills.MapDraft:
            assert "共同主语" in prompt
            return schema(focus="信道容量", branches=[dict(node=E1["end"], relation="等于",
                                                   evidence=E1["evidence"], why=E1["why"])])
        return schema.model_validate(GRAPH)

    monkeypatch.setattr(httpx.Client, "get", load)
    monkeypatch.setattr(study, "generate", generate)
    for data in [dict(quote=MATERIAL), dict(material=MATERIAL * 60), dict(general=True, material=MATERIAL)]:
        study.run_model("http://local", "me", "graph", skills.schemas["graph"][1], skills.Graph, data)
    assert seen == [skills.MapDraft, skills.Graph, skills.Graph]


def test_graph_equalities_merge_but_units_powers_and_distinct_variables_do_not():
    assert skills.concept_key("p 等于 1") == skills.concept_key("p=1.0")
    assert skills.concept_key("P=1") != skills.concept_key("p=1")
    assert skills.concept_key("p = 1 / 2") == skills.concept_key("p＝0.5")
    assert skills.concept_key("1 m") != skills.concept_key("1 M")
    assert skills.concept_key("L²") != skills.concept_key("L2")
    assert skills.concept_key("p 不等于 1") != skills.concept_key("p = 1")
    assert skills.concept_key("p=1/0") == "p=1/0"
    graph = skills.Graph(edges=[E2, {**E2, "start": "p 等于 1"},
                                {**E1, "start": "p = 1"}], focus="p=1.0")
    assert [e.start for e in graph.edges] == ["p=1", "p=1"] and graph.focus == "p=1"


def test_csv_numbers_times_and_line_numbers_are_derived_from_original_rows():
    data = "\ufeff时间_ms,电压_V\n0,1\n0.2,1.00\n0.4,0.9\n0.6,\n0.82,0.632\n1,0.705\n"
    item = audit_csv({"name": "实验.CSV", "text": data})
    facts = str(item["observed"])
    assert "第 2 至 5 行相邻差为 0.2" in facts
    assert "第 5 至 6 行相邻差为 0.22" in facts and "第 6 至 7 行相邻差为 0.18" in facts
    assert "电压_V 第 5 行" in str(item["check"]) and "等间隔" in str(item["check"])
    assert item["table"]["rows"][1] == {"line": 3, "values": ["0.2", "1.00"]}
    assert item["table"]["rows"][3]["values"][1] == ""
    sample = audit_csv({"name": "实验.csv", "text": "t;V\n1;1\n2;2\n1;3\n2;1e999", "truncated": True})
    assert "第 4 行的时间没有递增" in str(sample["check"])
    assert sample["table"]["truncated"] and len(sample["table"]["rows"]) == 3 and "1e999" not in str(sample)
    assert audit_csv({"name": "报告.txt", "text": data}) is None


def test_csv_issued_from_chat_and_workspace_includes_late_gaps(client, student):
    text = "时间/ms,输出/mV\n" + "".join(f"{n},{n + 18 if n != 1541 else ''}\n" for n in range(2000))
    asset = client.post("/api/files", params={"name": "光学实验12组.csv"}, content=text.encode("gb18030")).json()
    request = {"id": str(uuid4()), "kind": "lab", "source": {"asset_id": asset["id"]}}
    direct = client.post(ITEMS, json=request).json()
    assert direct["source"]["attachment_id"] == asset["id"]
    key, lease, path = start(client, "核对《光学实验12组.csv》里的实验数据")
    run, _ = store.load_execution(key, lease)
    assert run["payload"]["study_skill"] == "lab"
    assert run["payload"]["attachments"][0]["id"] == asset["id"]
    product = skills.generate_for_chat({**run, "attachment_context": [{"text": text[:6000]}]})
    assert product == direct["product"]
    assert "1543" in str(product["check"]) and "2000 行" in product["observed"][0]
    assert len(product["table"]["rows"]) == 20
    assert product["table"]["focus"] == [1541, 1542, 1543, 1544, 1545]
    assert {"line": 1543, "values": ["1541", ""], "check": True} in product["table"]["rows"]
    store.persist(key, lease, payload={**run["payload"], "study_product": product})
    store.finish(key, lease, "completed")
    student(1)
    assert client.post(ITEMS, json={**request, "id": str(uuid4())}).status_code == 404
    student()
    client.delete("/api/files/" + asset["id"]).raise_for_status()
    for item in [client.get(ITEMS + "/" + direct["id"]).json(),
                 client.get(path).json()["messages"][-1]["data"]["activities"][0]]:
        assert item["source"]["unavailable"] and "table" not in item["product"]


def complete_skill(client, kind, product, source=None, text="帮我画张知识图谱", **args):
    key, lease, path = start(client, text, **args)
    run, _ = store.load_execution(key, lease)
    assert run["payload"]["study_skill"] == kind
    store.persist(key, lease, payload={**run["payload"], "study_product": product, "source_info": source or {}})
    store.finish(key, lease, "completed")
    return path, client.get(path).json()["messages"][-1]["data"]["activities"][0]


def test_edge_hint_is_owned_and_used_for_both_explanation_and_practice(client, student):
    asset = client.post("/api/files?name=chapter.pdf", content=b"%PDF-fixture").json()["id"]
    other = client.post("/api/files?name=other.pdf", content=b"%PDF-other").json()["id"]
    src = {"asset_id": asset, "page": 3}
    path, graph = complete_skill(client, "graph", GRAPH, src)
    hint = {"activity_id": graph["id"], "edge_index": 1}
    for explain in (True, False):
        question = "解释这个关系" if explain else "就这条关系，考我一下"
        key, lease, _ = start(client, question, config={"auto_route": True, "study": {**hint, "explain": explain}},
                              source={"asset_id": other, "page": 7})
        run, _ = store.load_execution(key, lease)
        p = run["payload"]
        assert p["source"]["asset_id"] == asset and p["source"]["page"] == 3
        if explain:
            assert p["study_focus"] == E2 and run["capability"] == "chat"
        else:
            assert p["practice"]["focus"] == E2 and run["capability"] == "deep_question"
        store.finish(key, lease, "cancelled")
    cid = client.post(API + "conversations", json={}).json()["id"]
    req = {"id": str(uuid4()), "text": "考我一道单选题", "config": {"auto_route": True, "study": {**hint, "edge_index": 7}}}
    assert client.post(API + "conversations/" + cid + "/turns", json=req).status_code == 422
    student(1)
    cid = client.post(API + "conversations", json={}).json()["id"]
    req["config"]["study"] = hint
    assert client.post(API + "conversations/" + cid + "/turns", json=req).status_code == 404
    student()
    client.delete("/api/files/" + asset).raise_for_status()
    for row in (client.get(ITEMS + "/" + graph["id"]).json(), client.get(ITEMS).json()[0],
                client.get(path).json()["messages"][-1]["data"]["activities"][0]):
        assert row["source"] == {"unavailable": True}
        assert "evidence" not in str(row["product"])


def test_changed_note_disables_stale_citations_and_action(client, student):
    key = str(uuid4())
    note_id = str(uuid4())
    # Get an authenticated user's id without relying on the session cookie format.
    run, lease, _ = start(client, "你好")
    owner = store.load_execution(run, lease)[0]["owner"]
    store.finish(run, lease, "cancelled")
    with sessions.begin() as db:
        db.execute(notes.insert().values(id=note_id, owner=owner, origin="http://fixture", document=str(uuid4()), source={}))
        db.execute(activities.insert().values(id=key, owner=owner, kind="graph", product=GRAPH,
            created=100, source={"note_id": note_id, "note_revision": 1, "note_title": "复习"}))
    assert client.get(ITEMS + "/" + key).json()["product"]["edges"][1]["evidence"] == E2["evidence"]
    with sessions.begin() as db:
        db.execute(note_revisions.insert().values(id=str(uuid4()), owner=owner, note_id=note_id, revision=1,
            title="旧版", content=MATERIAL, created=110))
    result = client.get(ITEMS + "/" + key).json()
    assert result["source"]["changed"] and "evidence" not in str(result["product"])
    cid = client.post(API + "conversations", json={}).json()["id"]
    response = client.post(API + "conversations/" + cid + "/turns", json={"id": str(uuid4()),
        "text": "就这条关系考我一下", "config": {"auto_route": True, "study": {"activity_id": key, "edge_index": 0}}})
    assert response.status_code == 409


def test_flashcards_sync_conflict_view_and_followup(client, student):
    cards = {"cards": [{"front": "什么是码率？", "back": "每秒发送的信息量"},
                       {"front": "什么是容量？", "back": "每次使用的最大互信息"}]}
    path, deck = complete_skill(client, "flashcards", cards, text="做成几张记忆卡")
    url = ITEMS + "/" + deck["id"] + "/recall"
    payload = {"index": 0, "remembered": True, "revision": 0}
    for _ in range(2):
        assert client.post(url, json=payload).json()["answer"]["revision"] == 1
    assert client.post(url, json={**payload, "index": 1}).status_code == 409
    assert client.post(url, json={**payload, "index": 2}).status_code == 422
    assert client.get(path).json()["messages"][-1]["data"]["activities"][0]["answer"]["remembered"] == {"0": True}
    cfg = {"auto_route": True, "study": {"activity_id": deck["id"]}}
    key, lease, _ = start(client, "就刚才的内容考我一道单选题", config=cfg)
    r, _ = store.load_execution(key, lease)
    assert "码率" in r["payload"]["practice"]["focus"]
    store.finish(key, lease, "cancelled")
    student(1)
    assert client.post(url, json=payload).status_code == 404


def test_retry_only_once_and_never_publishes_duplicate_questions(client, student):
    original, path = issue(client, partial=True)
    cid = path.split("/")[-1]
    hint = {"auto_route": True, "study": {"retry_run": original}}
    key, lease, _ = start(client, "只补剩下的题", cid, config=hint)
    store.persist(key, lease, dispatched=True)
    store.persist(key, lease, "study_candidate", practice.candidate(final()), native_seq=2)
    store.finish(key, lease, "completed")
    latest = client.get(path).json()["messages"][-1]
    assert not latest["data"]["activity_ids"] and latest["data"]["study_issue"]["missing"] == 1
    assert sum("study_issue" in m["data"] for m in client.get(path).json()["messages"]) == 1
    hint = {"auto_route": True, "study": {"retry_run": key}}
    key, lease, _ = start(client, "只补剩下的题", cid, config=hint)
    pair = {**PAIR, "question_id": "q_new", "question": "信道从不翻转时，容量为多少？"}
    store.persist(key, lease, dispatched=True)
    store.persist(key, lease, "study_candidate", practice.candidate(final(pair)), native_seq=2)
    store.finish(key, lease, "completed")
    assert len(client.get(ITEMS).json()) == 2
    key, lease, _ = start(client, "只补剩下的题", cid, config=hint)
    run, _ = store.load_execution(key, lease)
    assert "practice" not in run["payload"] and "没有待补" in run["payload"]["material_clarification"]
    store.finish(key, lease, "cancelled")


def test_skill_retry_retains_material_but_not_an_unrelated_source(client, student):
    asset = client.post("/api/files?name=chapter.pdf", content=b"%PDF-fixture").json()["id"]
    key, lease, path = start(client, "把这一页画成知识图谱", source={"asset_id": asset, "page": 3})
    store.finish(key, lease, "completed", "未生成", retry_skill=True)
    assert client.get(path).json()["messages"][-1]["data"]["study_retry"] == "graph"
    hint = {"auto_route": True, "study": {"retry_skill": key}}
    retry, token, _ = start(client, "用原资料重试", path.split("/")[-1], config=hint)
    run, _ = store.load_execution(retry, token)
    assert run["payload"]["source"]["page"] == 3 and run["payload"]["skill_request"] == "把这一页画成知识图谱"
    store.persist(retry, token, payload={**run["payload"], "study_product": GRAPH})
    store.finish(retry, token, "completed")
    history = client.get(path).json()["messages"]
    assert history[-3]["data"]["study_resumed"] == retry and "study_retry" not in history[-3]["data"]


def test_combined_work_retains_graph_on_quiz_failure_and_filters_untrusted_text(client, student):
    key, lease, path = start(client, "根据原文画张知识图谱，再考我一道单选题")
    run, _ = store.load_execution(key, lease)
    assert run["payload"]["study_skill"] == "graph" and run["payload"]["practice"]["count"] == 1
    store.persist(key, lease, payload={**run["payload"], "study_product": GRAPH}, dispatched=True)
    store.persist(key, lease, "status", {"phase": "PRIVATE_NATIVE"})
    store.finish(key, lease, "failed", "PRIVATE_DRAFT", "PRIVATE_ERROR")
    latest = client.get(path).json()["messages"][-1]
    assert latest["data"]["activities"][0]["kind"] == "graph"
    assert latest["data"]["study_issue"]["missing"] == 1
    assert "PRIVATE" not in client.get(API + "runs/" + key + "/events").text
    assert "PRIVATE" not in str(latest)


def test_disable_switches_do_not_unseal_a_question(monkeypatch):
    body = TurnInput(id=uuid4(), text="就信道容量考我一下", config={"auto_route": True})
    monkeypatch.setenv("ALAN_STUDY_QUIZ", "false")
    _, fields = study_chat.route(None, None, None, body)
    assert "practice" not in fields and "暂时关闭" in fields["material_clarification"]
    monkeypatch.setenv("ALAN_STUDY_AUTO", "false")
    normal, fields = study_chat.route(None, None, None, body)
    assert normal.capability == "chat" and not fields
