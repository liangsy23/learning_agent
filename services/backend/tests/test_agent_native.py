"""Protocol regressions from real native receipts; not a model-quality test."""
from learning.agent_native import native_messages, recover_qwenpaw, tutor_visible_path, public_products, pending_mastery_cards, qwenpaw_cron_session


def qp_message(identity, role, text, meta=None, original=None):
    return {"id": identity, "role": role, "type": "message", "content": [{"type": "text", "text": text}],
            "metadata": {"original_id": original or identity, "metadata": meta or {}}}


def test_native_projection_deduplicates_original_ids_without_dropping_repeated_text():
    detail = {"messages": [qp_message("u1", "user", "继续"), qp_message("a1", "assistant", "好的", original="native-a"),
        qp_message("a2", "assistant", "好的", original="native-a"), qp_message("u2", "user", "继续")]}
    rows = native_messages("qwenpaw", detail)
    assert [(m["native_id"], m["text"]) for m in rows] == [("u1", "继续"), ("native-a", "好的"), ("u2", "继续")]


def test_qwenpaw_wrapped_metadata_preserves_causal_identity_and_terminal_state():
    row = qp_message("u1", "user", "确认保存", {"qwenpaw_client_message_id": "run-7", "qwenpaw_turn_state": {"status": "cancelled"}})
    result = native_messages("qwenpaw", {"messages": [row]})[0]
    assert result["client_id"] == "run-7" and result["state"] == "cancelled"


def test_qwenpaw_actual_canceled_spelling_finishes_even_without_assistant_reply():
    user=qp_message("u1","user","wait",{"alan_turn_id":"run-7","qwenpaw_turn_state":{"status":"canceled"}})
    assert recover_qwenpaw({"id":"run-7"},{"status":"idle","messages":[user]})=={"state":"cancelled","answer":""}


def test_native_projection_keeps_attachments_and_hides_tool_and_reasoning_events():
    rows = native_messages("qwenpaw", {"messages": [
        {"id": "tool", "type": "plugin_call", "role": "assistant", "content": [{"type": "text", "text": "internal"}]},
        {"id": "file", "type": "message", "role": "assistant", "content": [{"type": "file", "url": "native-file"}]},
    ]})
    assert len(rows) == 1 and rows[0]["text"] == "" and rows[0]["attachments"] == [{"type": "file", "url": "native-file"}]
    dt = native_messages("deeptutor", {"messages": [{"id": 27, "role": "user", "content": "重新计算", "metadata": {
        "client_submission_id": "submission-1", "turn_id": "native-turn"}, "events": [{"type": "thinking", "content": "private"}]}]})
    assert dt[0]["client_id"] == "submission-1" and dt[0]["turn_id"] == "native-turn" and "private" not in str(dt)


def test_recovery_requires_its_own_submission_even_if_text_matches():
    detail = {"status": "idle", "messages": [qp_message("u1", "user", "确认保存", {"qwenpaw_client_message_id": "another-run"}),
        qp_message("a1", "assistant", "保存成功")]}
    assert recover_qwenpaw({"id": "our-run"}, detail) is None


def test_recovery_distinguishes_cancelled_and_completed_and_stops_at_next_user():
    user = qp_message("u1", "user", "计算", {"qwenpaw_client_message_id": "our-run", "qwenpaw_turn_state": {"status": "completed"}})
    detail = {"status": "idle", "messages": [user, qp_message("a1", "assistant", "3.6 V"),
        qp_message("u2", "user", "另一件事"), qp_message("a2", "assistant", "别的回答")]}
    assert recover_qwenpaw({"id": "our-run"}, detail) == {"state": "completed", "answer": "3.6 V"}
    user["metadata"]["metadata"]["qwenpaw_turn_state"]["status"] = "cancelled"
    assert recover_qwenpaw({"id": "our-run"}, detail)["state"] == "cancelled"


def test_duplicate_native_user_projection_keeps_the_latest_terminal_metadata():
    before = qp_message("u1", "user", "继续", {"qwenpaw_client_message_id": "r"}, original="native-user")
    after = qp_message("u2", "user", "继续", {"qwenpaw_client_message_id": "r", "qwenpaw_turn_state": {"status": "cancelled"}}, original="native-user")
    detail = {"status": "idle", "messages": [before, qp_message("a", "assistant", "部分回答"), after]}
    assert recover_qwenpaw({"id": "r"}, detail)["state"] == "cancelled"


def test_imported_original_turn_is_recovered_by_its_original_identity():
    detail = {"status": "idle", "messages": [qp_message("original-user", "user", "继续"), qp_message("a", "assistant", "完成") ]}
    assert recover_qwenpaw({"id": "new-canonical-id", "payload": {"native_user_message": "original-user"}}, detail)["answer"] == "完成"


def test_native_branch_projection_uses_longest_path_and_explicit_selection():
    nodes = [{"id": 1, "parent_message_id": None}, {"id": 2, "parent_message_id": 1},
        {"id": 3, "parent_message_id": 2}, {"id": 4, "parent_message_id": 3}, {"id": 5, "parent_message_id": 2}]
    assert [n["id"] for n in tutor_visible_path({"messages": nodes})] == [1, 2, 3, 4]
    assert [n["id"] for n in tutor_visible_path({"messages": nodes, "preferences": {"selected_branches": {"2": 5}}})] == [1, 2, 5]


def test_native_branch_projection_handles_long_history_orphans_and_cycles():
    nodes = [{"id": i, "parent_message_id": i-1 if i > 1 else None} for i in range(1, 2501)]
    assert len(tutor_visible_path({"messages": nodes})) == 2500
    assert len(tutor_visible_path({"messages": [{"id": 11, "parent_message_id": 99}, {"id": 12, "parent_message_id": 11}]})) == 2
    assert len(tutor_visible_path({"messages": [{"id": 1, "parent_message_id": 2}, {"id": 2, "parent_message_id": 1}]})) <= 2


def test_real_tool_metadata_envelope_preserves_card_without_private_answer_key():
    card = {"question_id": "q1", "prompt": "求时间常数", "options": []}
    event = {"metadata": {"tool_metadata": {"mastery_question": card, "mastery_quiz": {"expected_answer": "private"}}}}
    assert public_products([event]) == [{"mastery_question": card}]
    rows = native_messages("deeptutor", {"messages": [{"id": 1, "role": "assistant", "content": "", "events": [event]}]})
    assert len(rows) == 1 and rows[0]["products"] == [{"mastery_question": card}]
    assert "private" not in str(rows)


def test_card_stays_answerable_until_final_grade_or_explicit_skip():
    question = {"products": [{"mastery_question": {"question_id": "q1"}}]}
    clarifying = {"products": [{"mastery_grade": {"question_id": "q1", "final": False}}]}
    assert "q1" in pending_mastery_cards([question, clarifying])
    final = {"products": [{"mastery_grade": {"question_id": "q1", "final": True}}]}
    assert not pending_mastery_cards([question, clarifying, final])
    assert "q1" in pending_mastery_cards([question, {"mastery_skip": {"question_id": "q1"}}])
    assert not pending_mastery_cards([question, {"completed_skip": {"question_id": "q1"}}])


def test_grade_receipt_uses_public_result_not_private_navigation():
    grade = {"question_id": "q1", "is_correct": False, "final": True, "feedback": "检查单位换算"}
    event = {"data": {"metadata": {"tool_metadata": {"mastery_grade": {
        "question_id": "q1", "result": grade, "next": {"session_id": "private"}, "instruction": "internal"}}}}}
    assert public_products([event]) == [{"mastery_grade": grade}]


def test_grade_uses_only_same_card_or_child_submission_across_live_and_imported_history():
    from learning.agent_native import verified_grade_event
    raw = {"question_id": "parent", "learner_answer": "wrapped prompt", "feedback": "check units", "results": [
        {"question_id": "child", "learner_answer": "wrapped prompt"},
        {"question_id": "unanswered", "learner_answer": "wrapped prompt"}]}
    event = {"metadata": {"tool_metadata": {"mastery_grade": {"result": raw}}}}
    submitted = {"question_id": "parent", "text": "my total", "answers": {"child": "my choice"}}
    expected = {"question_id": "parent", "learner_answer": "my total", "feedback": "check units", "results": [
        {"question_id": "child", "learner_answer": "my choice"}, {"question_id": "unanswered"}]}
    assert public_products([event], submitted) == [{"mastery_grade": expected}]
    assert verified_grade_event(event, submitted)["metadata"]["tool_metadata"]["mastery_grade"]["result"] == expected
    imported = native_messages("deeptutor", {"messages": [{"id": 1, "role": "assistant", "content": "", "events": [event]}]})
    assert "learner_answer" not in str(imported) and "wrapped prompt" not in str(imported)
    assert raw["learner_answer"] == "wrapped prompt"


def test_final_visual_envelope_survives_usage_metadata_without_exporting_loop_state():
    envelope = {"schema_version": "deeptutor.visualization/v1", "render_type": "html",
        "renderer": {"target": "native"}, "payload": {"format": "html", "data": "<html>plot</html>"}}
    result = {**envelope, "metadata": {"usage_summary": {}}, "loop": {"private": True}}
    assert public_products([{"metadata": result}]) == [{"visualization": envelope}]
    assert public_products([{"metadata": {"tool_metadata": {"visualization": {"status": "submitted"}}}}, {"metadata": result}]) == [{"visualization": envelope}]
    assert public_products([{"metadata": {"visualization": envelope}}]) == [{"visualization": envelope}]
    assert public_products([{"metadata": {"visualization": {"schema_version": "deeptutor.visualization/v1"}}}, {"metadata": result}]) == [{"visualization": envelope}]


def test_research_outline_and_partial_report_are_real_products():
    outline = {"outline_preview": True, "topic": "RC", "sub_topics": [{"title": "实验"}], "research_config": {"depth": "quick"}, "response": ""}
    assert public_products([{"metadata": outline}])[0]["research_outline"]["topic"] == "RC"
    result = {"response": "报告", "metadata": {"mode": "agentic_research", "partial": True, "citation_count": 3}}
    assert public_products([{"data": result}]) == [{"research_report": {"partial": True, "citation_count": 3}}]


def test_cron_child_identity_matches_the_actual_native_execution():
    assert qwenpaw_cron_session("alan-b74c3ec5-c303-4365-9375-0d1572cfd2ba", "66e9df30-02f3-4a37-b450-8fe1d629b8eb") == "cron:alan-b74c3ec5-c303-43-5652925ea9:job:66e9df30-02f3-4a37-b4-6ab855a404"


def test_native_reader_binds_document_and_viewport_then_explicitly_clears_them(monkeypatch):
    import asyncio,json
    from contextlib import asynccontextmanager
    from learning import agent_native
    sent=[]
    class Socket:
        async def send(self,text):sent.append(json.loads(text))
        async def close(self):pass
        def __aiter__(self):return self.events()
        async def events(self):
            for e in [
                {'type':'tool_call','content':'not the tool name','metadata':{'tool_name':'read_material'}},
                {'type':'tool_result','metadata':{'tool_name':'read_material','tool_metadata':{'locator':2}}},
                {'type':'done','metadata':{'status':'completed'}},
            ]:yield json.dumps(e)
    @asynccontextmanager
    async def connection(*args,**kwargs):yield Socket()
    monkeypatch.setattr(agent_native,'connect',connection)
    async def exercise():
        adapter=agent_native.DeepTutor({'origin':'http://native'})
        base={'id':'submit','capability':'immersive_reading'}
        selected={'reading_material_id':'owned-native-document','reading_material_revision':3,
            'reading_viewport':{'locator':2},'reading_references':[{'material_id':'owned-native-document','revision':3,'locators':[2]}]}
        try:
            events=[e async for e in adapter.stream({**base,'payload':selected},'read page 2',False)]
            await asyncio.sleep(0)
            [e async for e in adapter.stream({**base,'id':'next','capability':'chat','payload':{}},'ordinary chat',False)]
            answer={'question_id':'q1','text':'my actual response'}
            [e async for e in adapter.stream({**base,'id':'answer','capability':'mastery_path',
                 'payload':{**selected,'mastery_answer':answer}},'[Reading Sections] augmented context',False)]
            return events
        finally:await adapter.close()
    events=asyncio.run(exercise())
    assert sent[0]['reading_material_id']=='owned-native-document'
    assert sent[0]['reading_material_revision']==3 and sent[0]['reading_viewport']=={'locator':2}
    assert sent[0]['reading_references'][0]['locators']==[2]
    assert sent[1]['reading_material_id'] is None and sent[1]['reading_viewport'] is None
    assert sent[1]['reading_workspace_id'] is None and sent[1]['reading_references']==[]
    assert sent[2]['content'] == 'my actual response' and sent[2]['mastery_answer']['question_id'] == 'q1'
    assert sent[2]['reading_material_id'] is None and sent[2]['reading_references'] == []
    tools=[e['data']for e in events if e['kind']=='tool']
    assert [(t['name'],t['state'])for t in tools]==[('read_material','running'),('read_material','done')]


def test_native_failed_tool_receipts_do_not_become_success_or_fail_the_whole_turn(monkeypatch):
    import asyncio, json
    from contextlib import asynccontextmanager
    from learning import agent_native

    class Socket:
        async def send(self, text): pass
        async def close(self): pass
        def __aiter__(self): return self.events()
        async def events(self):
            # Native search uses tool_metadata.error; fetch publishes a separate
            # call_status error before a result with only its URL. Calls may run
            # concurrently, so another call with the same tool must stay valid.
            for event in [
                {'type': 'tool_result', 'metadata': {'tool_name': 'web_search', 'tool_metadata': {'error': 'Search failed: HTTP 422'}}},
                {'type': 'progress', 'metadata': {'tool_name': 'web_fetch', 'call_id': 'failed-fetch', 'trace_kind': 'call_status', 'call_state': 'error'}},
                {'type': 'tool_result', 'metadata': {'tool_name': 'web_fetch', 'call_id': 'good-fetch', 'tool_metadata': {'char_count': 3547}}},
                {'type': 'tool_result', 'metadata': {'tool_name': 'web_fetch', 'call_id': 'failed-fetch', 'tool_metadata': {'url': 'https://example.test/missing'}}},
                {'type': 'tool_result', 'seq': 1178, 'metadata': {'tool_name': 'ask_user', 'tool_metadata': {'ask_user': {'intro': None, 'questions': [{'id': 'frequency', 'prompt': '最低频率是多少？'}]}}}},
                {'type': 'content', 'content': '已核对可读原文；另一来源无法读取。'},
                {'type': 'done', 'metadata': {'status': 'completed'}},
            ]: yield json.dumps(event)

    @asynccontextmanager
    async def connection(*args, **kwargs): yield Socket()
    monkeypatch.setattr(agent_native, 'connect', connection)
    async def exercise():
        adapter = agent_native.DeepTutor({'origin': 'http://native'})
        try:
            return [e async for e in adapter.stream({'id': 'submission', 'capability': 'chat', 'payload': {}}, '核查', False)]
        finally: await adapter.close()
    events = asyncio.run(exercise())
    assert [e['data']['state'] for e in events if e['kind'] == 'tool'] == ['failed', 'failed', 'done', 'failed']
    waiting = next(e for e in events if e['kind'] == 'waiting')
    assert waiting['seq'] == 1178 and waiting['data']['questions'][0]['id'] == 'frequency'
    assert waiting['data']['text'] == '最低频率是多少？'
    assert events[-1]['data']['state'] == 'completed'
    assert events[-1]['data']['answer'] == '已核对可读原文；另一来源无法读取。'


def test_native_tool_failure_uses_structure_not_words_in_valid_source():
    from learning.agent_native import tutor_tool_failed
    assert tutor_tool_failed({'success': False})
    assert tutor_tool_failed({'tool_metadata': {'success': False}})
    assert not tutor_tool_failed({'tool_metadata': {'error': False, 'title': 'How to measure error'}})
    assert not tutor_tool_failed({'title': 'HTTP error handling', 'success': True})
