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


class Plugin:
    def register(self, context):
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
