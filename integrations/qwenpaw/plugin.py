import json
import os

import httpx
from qwenpaw.plugins.skills import SkillSpec
from qwenpaw.plugins.tools import ToolResult, ToolSpec


async def authorize(client, call, write=False):
    response = await client.post(os.environ["LEARNING_BACKEND"] + "/internal/runtime/agent-session",
        headers={"Authorization": "Bearer " + os.environ["TOOL_TICKET"]}, json={
            "user_id": call.identity.user_id, "session_id": call.identity.session_id,
            "agent_id": os.environ.get("LEARNING_AGENT_ID", "default"), "channel": call.identity.channel, "write": write})
    response.raise_for_status()
    if response.json()["subject"] != os.environ["LEARNING_SUBJECT"]:
        raise ValueError("Unexpected callback owner")


async def probe(call, arguments):
    if arguments:
        raise ValueError("Probe does not accept arguments")
    async with httpx.AsyncClient(trust_env=False, timeout=10) as client:
        await authorize(client, call)
        result = await client.get(
            os.environ["LEARNING_BACKEND"] + "/internal/runtime/probe",
            headers={"Authorization": "Bearer " + os.environ["TOOL_TICKET"]},
        )
        result.raise_for_status()
        data = result.json()
    if data["subject"] != os.environ["LEARNING_SUBJECT"]:
        raise ValueError("Unexpected callback owner")
    return ToolResult.text(json.dumps(data))


async def conversation(call, arguments):
    if arguments:
        raise ValueError("Conversation context does not accept identity arguments")
    async with httpx.AsyncClient(trust_env=False, timeout=15) as client:
        response = await client.post(os.environ["LEARNING_BACKEND"] + "/internal/runtime/conversation",
            headers={"Authorization": "Bearer " + os.environ["TOOL_TICKET"]}, json={
                "user_id": call.identity.user_id, "session_id": call.identity.session_id,
                "agent_id": os.environ.get("LEARNING_AGENT_ID", "default"), "channel": call.identity.channel})
        response.raise_for_status();data = response.json()
    if data.pop("subject") != os.environ["LEARNING_SUBJECT"]:
        raise ValueError("Unexpected callback owner")
    return ToolResult.text(json.dumps(data, ensure_ascii=False))


async def report(call, arguments):
    async with httpx.AsyncClient(trust_env=False, timeout=15) as client:
        response = await client.post(os.environ["LEARNING_BACKEND"] + "/internal/runtime/conversation/report",
            headers={"Authorization":"Bearer " + os.environ["TOOL_TICKET"]}, json={**arguments,
                "user_id":call.identity.user_id, "session_id":call.identity.session_id,
                "agent_id":os.environ.get("LEARNING_AGENT_ID","default"), "channel":call.identity.channel})
        response.raise_for_status();data=response.json()
    if data.pop("subject") != os.environ["LEARNING_SUBJECT"]:
        raise ValueError("Unexpected callback owner")
    return ToolResult.text(json.dumps(data,ensure_ascii=False))


async def create_note(call, arguments):
    session = {"user_id": call.identity.user_id, "session_id": call.identity.session_id,
               "agent_id": os.environ.get("LEARNING_AGENT_ID", "default"), "channel": call.identity.channel}
    async with httpx.AsyncClient(trust_env=False, timeout=30) as client:
        response = await client.post(os.environ["LEARNING_BACKEND"] + "/internal/runtime/workspace/notes",
            headers={"Authorization": "Bearer " + os.environ["TOOL_TICKET"]}, json={**arguments, "session": session})
        response.raise_for_status()
        data = response.json()
    if data.pop("subject") != os.environ["LEARNING_SUBJECT"]:
        raise ValueError("Unexpected callback owner")
    return ToolResult.text(json.dumps(data, ensure_ascii=False))


def classroom_tool(path, name, description, properties, required=(), write=False):
    async def query(call, arguments):
        async with httpx.AsyncClient(trust_env=False, timeout=15) as client:
            await authorize(client, call, write)
            response = await client.request(
                "POST" if write else "GET",
                os.environ["LEARNING_BACKEND"] + "/internal/runtime/" + path,
                headers={"Authorization": "Bearer " + os.environ["TOOL_TICKET"]},
                **({"json": arguments} if write else {"params": arguments}),
            )
            response.raise_for_status()
            data = response.json()
        if data.pop("subject") != os.environ["LEARNING_SUBJECT"]:
            raise ValueError("Unexpected callback owner")
        return ToolResult.text(json.dumps(data, ensure_ascii=False))

    return ToolSpec(
        name,
        description,
        {
            "type": "object",
            "properties": properties,
            "required": list(required),
            "additionalProperties": False,
        },
        query,
        enabled=True,
    )


class Plugin:
    def register(self, context):
        context.register_skills(SkillSpec())
        context.register_tool(ToolSpec("learning_conversation", "读取阿蓝中同一会话的近期消息、更正和学习题卡记录。定时工作执行前先读取，按最新用户指示执行。", {"type":"object", "properties":{}, "additionalProperties":False}, conversation, enabled=True))
        context.register_tool(ToolSpec("learning_report", "读取当前阿蓝会话的完整研究报告。message_id 来自会话背景；长报告按 next_offset 继续读取，不能把正文节选当作完整内容。", {"type":"object","properties":{"message_id":{"type":"string"},"offset":{"type":"integer","minimum":0}},"required":["message_id"],"additionalProperties":False}, report, enabled=True))
        offset = {"type": "integer", "minimum": 0}
        context.register_tool(
            classroom_tool(
                "lessons",
                "learning_lessons",
                "按时间查询学生课次及录音状态，默认最近已开始的课程优先。可按课程名筛选。用 next_offset 翻页。",
                {
                    "course": {"type": "string"},
                    "upcoming": {"type": "boolean"},
                    "offset": offset,
                },
            )
        )
        context.register_tool(
            classroom_tool(
                "lesson",
                "learning_lesson_evidence",
                "读取指定课次的录音、转写时间段、教师讲授证据和学生主动标记。多条录音时请用 recording_id 读取内容，有 next_offset 时可翻页。",
                {
                    "lesson_id": {"type": "string"},
                    "recording_id": {"type": "string"},
                    "offset": offset,
                },
                ("lesson_id",),
            )
        )
        context.register_tool(
            classroom_tool(
                "questions",
                "learning_questions",
                "查询学生标记过的疑问、原句和录音时间，按最近课次排序。",
                {"offset": offset},
            )
        )

        text = {"type": "string"}
        context.register_tool(ToolSpec("learning_create_note",
            "学生明确要求记下或新建笔记时，将整理好的标题和正文保存到本人资料库。当前学习资料会自动关联。成功后才说明已保存。",
            {"type": "object", "properties": {"title": text, "content": text}, "required": ["title", "content"],
             "additionalProperties": False}, create_note, enabled=True))
        context.register_tool(
            classroom_tool(
                "workspace/notes",
                "learning_notes",
                "列出本人笔记，或读取指定笔记的正文、课堂来源和当前 revision。",
                {"note_id": text},
            )
        )
        context.register_tool(
            classroom_tool(
                "workspace/page",
                "learning_material_page",
                "读取本人 PDF 的指定页或 PPTX 的指定幻灯片。",
                {"asset_id": text, "page": {"type": "integer", "minimum": 1}},
                ("asset_id", "page"),
            )
        )
        context.register_tool(
            classroom_tool(
                "workspace/annotate",
                "learning_annotate_page",
                "学生要求修改资料批注时，先读取该页及 annotation_version，再提交批注。",
                {
                    "asset_id": text,
                    "page": {"type": "integer", "minimum": 1},
                    "version": text,
                    "content": text,
                },
                ("asset_id", "page", "version", "content"),
                write=True,
            )
        )
        context.register_tool(
            classroom_tool(
                "workspace/edit",
                "learning_edit_note",
                "学生要求修改笔记时，先读最新正文与 revision，再提交完整更新。保留未要求修改的内容。",
                {"note_id": text, "revision": offset, "title": text, "content": text},
                ("note_id", "revision", "title", "content"),
                write=True,
            )
        )

        context.register_tool(
            ToolSpec(
                "foundation_probe",
                "Check your Learning Backend connection",
                {"type": "object", "properties": {}, "additionalProperties": False},
                probe,
                enabled=True,
            )
        )
        context.register_tool(classroom_tool(
            "reminders", "learning_set_reminder",
            "用户明确要求提醒时，设置本人的一次性提醒。when 为带时区的 ISO 日期时间，如 2026-12-04T19:00:00+08:00。缺少必要时间先询问用户。",
            {"title":{"type":"string"},"when":{"type":"string"}},
            ("title","when"), write=True,
        ))
        context.register_tool(classroom_tool(
            "plan", "learning_plan", "读取本人的跟进事项、提醒时间、截止说明、当前当地时间和休息状态。",
            {},
        ))
        context.register_tool(classroom_tool(
            "plan/reschedule", "learning_reschedule",
            "学生确认改期后修改同一事项。先读 learning_plan 核对事项和原提醒（没有原提醒则 expected_time 填0）。when 需要包含时区。",
            {"goal_id": text, "expected_time": {"type": "integer", "minimum": 0}, "when": text},
            ("goal_id", "expected_time", "when"), write=True,
        ))
        context.register_tool(classroom_tool(
            "plan/rest", "learning_rest",
            "学生明确要求暂停学习提醒若干天时设置休息，保留事项；仅在学生明确要求恢复时用 0。主动聊天照常。",
            {"days": {"type": "integer", "minimum": 0, "maximum": 366}}, ("days",), write=True,
        ))


plugin = Plugin()
