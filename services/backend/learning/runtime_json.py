import json

import httpx

from . import local_model, study_calls
from .reply_style import clean_scroll_headline


def structured_reply(text):
    """QwenPaw sometimes appends its memory index after a valid JSON reply."""
    text = text.strip()
    if text.endswith(("⟧", "〛", "-->")):
        text = clean_scroll_headline(text)
    return text.removeprefix("```json").removesuffix("```").strip()


def generate(url, owner, session, prompt, schema, trigger, *, session_thinking=None, images=()):
    if local_model.enabled(url):
        if images:
            raise ValueError("Local text model cannot read images")
        with study_calls.session(url, owner, session) as stopped:
            result = local_model.complete(prompt, schema)
            if stopped is not None and stopped.is_set():
                raise study_calls.Interrupted
            return result
    with httpx.Client(
        base_url=url, headers={"X-Agent-Id": "default"}, trust_env=False, timeout=75
    ) as client:
        payload = {
            "session_id": session,
            "user_id": owner,
            "channel": "console",
            # QwenPaw's native workspace applies this whitelist to the current
            # request, including when it is an ordinary console turn. Empty
            # denies workspace/extras/memory tools. Skills have a separate
            # native reader, so scope that list too. The registered Skill and
            # all lesson evidence are already in the prepared prompt.
            # Neither field mutates the interactive agent configuration.
            "request_context": {
                "source": trigger,
                "subagent_allowed_tools": [],
                "subagent_skills": [],
            },
            "input": [
                {
                    "type": "message",
                    "role": "user",
                    "content": [{"type": "text", "text": prompt}, *images],
                }
            ],
        }
        from .terra import enabled, structured_owner, MODEL
        if enabled(structured_owner(owner, session)):
            payload["request_context"]["session_model"] = {"provider_id": "alan-terra", "model": MODEL}
        if session_thinking:
            payload["request_context"]["session_thinking"] = {"level": session_thinking}
        with study_calls.session(url, owner, session) as stopped, client.stream(
                "POST", "/api/console/chat", json=payload) as response:
            if session_thinking and response.status_code == 422:
                response.read()
            response.raise_for_status()
            for line in response.iter_lines():
                if stopped is not None and stopped.is_set():
                    raise study_calls.Interrupted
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
                        return schema.model_validate_json(structured_reply(replies[-1]))
    raise ValueError("incomplete decision")
