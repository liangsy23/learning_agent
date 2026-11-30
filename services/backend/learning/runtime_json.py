import json

import httpx

from .assistant_api import STUDY_TOOLS


def generate(url, owner, session, prompt, schema, trigger):
    with httpx.Client(
        base_url=url, headers={"X-Agent-Id": "default"}, trust_env=False, timeout=75
    ) as client:
        r = client.get("/api/tools")
        r.raise_for_status()
        if any(t["enabled"] and t["name"] not in STUDY_TOOLS for t in r.json()):
            raise ValueError("dedicated runtime required")
        payload = {
            "session_id": session,
            "user_id": owner,
            "channel": "console",
            "request_context": {"source": trigger},
            "input": [
                {
                    "type": "message",
                    "role": "user",
                    "content": [{"type": "text", "text": prompt}],
                }
            ],
        }
        with client.stream("POST", "/api/console/chat", json=payload) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if not line.startswith("data:"):
                    continue
                raw = line[5:].strip()
                if not raw or raw == "[DONE]":
                    continue
                event = json.loads(raw)
                if event.get("status") == "completed" and "output" in event:
                    replies = [
                        "".join(
                            p.get("text", "")
                            for p in m.get("content", [])
                            if p.get("type") == "text"
                        )
                        for m in event["output"]
                        if m.get("type") == "message" and m.get("role") == "assistant"
                    ]
                    if replies:
                        return schema.model_validate_json(
                            replies[-1]
                            .strip()
                            .removeprefix("```json")
                            .removesuffix("```")
                            .strip()
                        )
    raise ValueError("incomplete decision")
