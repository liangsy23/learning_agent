import asyncio
import json
from uuid import uuid4

from learning.assistant_api import visible_messages, visible_reply_frames


def message(kind, text, role="assistant", **fields):
    return {
        "type": kind,
        "role": role,
        "content": [{"type": "text", "text": text}],
        **fields,
    }


def collect(events):
    async def lines():
        for event in events:
            yield "data: " + json.dumps(event)

    async def frames():
        return [json.loads(row) async for row in visible_reply_frames(lines())]

    return asyncio.run(frames())


def test_stream_and_history_expose_only_the_final_answer_and_verified_sources():
    recording = str(uuid4())
    evidence = {
        "type": "plugin_call_output",
        "content": [{"data": {
            "name": "learning_questions",
            "state": "success",
            "output": json.dumps({"questions": [{
                "recording_id": recording, "course": "电路", "segment": 2,
                "start_ms": 12000, "quote": "原话",
            }]}),
        }}],
    }
    output = [
        message("message", "这节课讲到哪？", role="user"),
        message("reasoning", "内部思考"),
        message("message", "我先找一下"),
        {"type": "plugin_call"},
        evidence,
        message("message", f"讲到了谐振。[来源:{recording}:2]", status="completed"),
    ]
    events = [
        {"object": "message", "id": "r", "type": "reasoning", "role": "assistant"},
        {"object": "content", "msg_id": "r", "type": "text", "delta": True, "text": "内部思考"},
        {"object": "content", "msg_id": "unknown", "type": "text", "delta": True, "text": "未知来源"},
        {"object": "message", "id": "t", "type": "plugin_call", "role": "assistant"},
        {"object": "content", "msg_id": "t", "type": "data", "data": {"name": "learning_questions"}},
        {"object": "message", "id": "a", "type": "message", "role": "assistant"},
        {"object": "content", "msg_id": "a", "type": "text", "delta": True, "text": "讲到了谐振。"},
        {"object": "response", "status": "completed", "output": output},
    ]
    result = collect(events)
    assert [(x["event"], x.get("phase")) for x in result if x["event"] != "tool"] == [
        ("status", "retrieving"), ("delta", None), ("status", "answering"), ("done", None),
    ]
    assert [x["name"] for x in result if x["event"] == "tool"] == ["learning_questions"]
    assert result[-1]["message"] == visible_messages(output)[1]
    assert result[-1]["message"]["text"] == "讲到了谐振。"
    assert result[-1]["message"]["sources"][0]["start_ms"] == 12000


def test_interrupted_tool_call_does_not_turn_a_preamble_into_an_answer():
    output = [
        message("message", "旧问题", role="user"),
        message("message", "旧答案"),
        message("message", "新问题", role="user"),
        message("message", "我先查一下"),
        {"type": "plugin_call"},
        message("message", "未完成", status="in_progress"),
    ]
    assert [row["text"] for row in visible_messages(output)] == ["旧问题", "旧答案", "新问题"]
    result = collect([{"status": "completed", "output": output}])
    assert [row["event"] for row in result] == ["error"]
def test_internal_scroll_headline_is_not_displayed_on_reload():
    from learning.reply_style import clean_reply
    assert clean_reply("**解释**\n\n⟦ LC 共振｜状态：已完成｜锚点：LC ⟧") == "**解释**"
    assert clean_reply("答案\n<!-- 〚 internal | done 〛 -->") == "答案"
    assert clean_reply("表达式 ⟦x⟧ 的含义") == "表达式 ⟦x⟧ 的含义"
    assert clean_reply("要继续吗？⟦ 建议｜已给出：两道题｜锚点：量纲 ⟧") == "要继续吗？"
    assert clean_reply("要继续吗？⟦ 建议", streaming=True) == "要继续吗？"
    assert clean_reply("⟦x⟧") == "⟦x⟧"
    assert clean_reply("`例子⟦ 指标｜锚点：p ⟧`") == "`例子⟦ 指标｜锚点：p ⟧`"


def test_native_reading_preserves_page_markers_links_and_code():
    from learning.reply_style import clean_reply
    literal = '增益为1.8 [p.2]，上限6.8 V [pp.2–3]。'
    assert clean_reply(literal) == clean_reply(literal, streaming=True) == literal
    literal='`[p.2]`\n```text\n[p.2]\n```\n[p.2](https://example.com/page)'
    assert clean_reply(literal)==literal


def test_stream_replaces_tool_preamble_and_handles_cumulative_snapshots():
    events = [
        {"object":"message","id":"a","type":"message","role":"assistant"},
        {"object":"content","msg_id":"a","type":"text","delta":True,"text":"我先查一下"},
        {"object":"message","id":"t","type":"plugin_call","role":"assistant"},
        {"object":"message","id":"b","type":"message","role":"assistant"},
        {"object":"content","msg_id":"b","type":"text","delta":True,"text":"答案"},
        {"object":"content","msg_id":"b","type":"text","delta":True,"text":"正在出现"},
        {"object":"content","msg_id":"b","type":"text","delta":False,"text":"答案正在出现"},
        {"object":"content","msg_id":"b","type":"text","delta":True,"text":"\n⟦ 内部索引"},
        {"status":"completed","output":[message("message","答案正在出现",status="completed")]},
    ]
    result = collect(events)
    assert [r["text"] for r in result if r["event"]=="delta"] == ["我先查一下","答案","正在出现"]
    assert any(r=={"event":"replace","text":""} for r in result)
    assert result[-1]["message"]["text"] == "答案正在出现"
