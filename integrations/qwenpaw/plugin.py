import json
import os

import httpx
from qwenpaw.plugins.tools import ToolResult, ToolSpec


async def probe(call, arguments):
    if arguments or call.identity.user_id != os.environ["LEARNING_SUBJECT"]:
        raise ValueError("Runtime identity mismatch")
    async with httpx.AsyncClient(trust_env=False, timeout=10) as client:
        result = await client.get(
            os.environ["LEARNING_BACKEND"] + "/internal/runtime/probe",
            headers={"Authorization": "Bearer " + os.environ["TOOL_TICKET"]},
        )
        result.raise_for_status()
        data = result.json()
    if data["subject"] != call.identity.user_id:
        raise ValueError("Unexpected callback owner")
    return ToolResult.text(json.dumps(data))


def classroom_tool(path, name, description, properties, required=()):
    async def query(call, arguments):
        if call.identity.user_id != os.environ["LEARNING_SUBJECT"]:
            raise ValueError("Runtime identity mismatch")
        async with httpx.AsyncClient(trust_env=False, timeout=15) as client:
            response = await client.get(
                os.environ["LEARNING_BACKEND"] + "/internal/runtime/" + path,
                headers={"Authorization": "Bearer " + os.environ["TOOL_TICKET"]},
                params=arguments,
            )
            response.raise_for_status()
            data = response.json()
        if data.pop("subject") != call.identity.user_id:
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

        context.register_tool(
            ToolSpec(
                "foundation_probe",
                "Check your Learning Backend connection",
                {"type": "object", "properties": {}, "additionalProperties": False},
                probe,
                enabled=True,
            )
        )


plugin = Plugin()
