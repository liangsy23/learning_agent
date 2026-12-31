"""Native protocols only. Execution stays in DeepTutor and QwenPaw."""
import asyncio
import json
import hashlib
import re
from urllib.parse import quote

import httpx
from websockets.asyncio.client import connect


def qwenpaw_cron_session(target, job):
    """QwenPaw 2.3.1b2's bounded dedicated cron identity, not a prefix guess."""
    def component(value, fallback):
        raw = (value or "").strip()
        normalized = re.sub(r"[^A-Za-z0-9._-]+", "-", raw).strip("._-")
        if normalized and normalized == raw and len(normalized) <= 32:
            return normalized
        digest = hashlib.sha256(raw.encode()).hexdigest()[:10]
        prefix = (normalized or fallback)[:21].rstrip("._-") or fallback
        return prefix + "-" + digest
    return "cron:" + component(target, "session") + ":job:" + component(job, "job")


def text_content(message):
    value = message.get("content", "")
    if isinstance(value, str):
        return value
    return "".join(p.get("text", "") for p in value or [] if p.get("type") == "text")


def message_metadata(message):
    outer = message.get("metadata") or {}
    nested = outer.get("metadata")
    return nested if isinstance(nested, dict) else outer


def tutor_tool_failed(metadata):
    """Use native structured failure receipts, never infer success from prose."""
    values = [metadata, metadata.get("tool_metadata")]
    return any(isinstance(value, dict) and (
        value.get("success") is False or bool(value.get("error")) or
        value.get("call_state") in ("error", "failed")
    ) for value in values)


def tutor_waiting(metadata):
    # Native 1.7.4 ask_user pauses on its structured tool_result. It does not
    # necessarily emit a separate wait_for_input event.
    inner = metadata.get("tool_metadata") or metadata
    ask = inner.get("ask_user") if isinstance(inner, dict) else None
    questions = ask.get("questions") if isinstance(ask, dict) else None
    if not isinstance(questions, list) or not questions or not all(
        isinstance(q, dict) and isinstance(q.get("id"), str) and
        isinstance(q.get("prompt"), str) for q in questions
    ):
        return None
    return {"text": ask.get("intro") or "\n".join(q["prompt"] for q in questions), "questions": questions}


def verified_grade(value, submitted=None, question_id=None):
    """An upstream answer echo may contain the entire tutor prompt. Use the submitted card only."""
    if isinstance(value, list):
        return [verified_grade(item, submitted, question_id) for item in value]
    if not isinstance(value, dict):
        return value
    question_id = value.get("question_id") or question_id
    clean = {k: verified_grade(v, submitted, question_id) for k, v in value.items() if k != "learner_answer"}
    if "learner_answer" in value and submitted and question_id:
        text = (submitted.get("answers") or {}).get(question_id)
        if text is None and submitted.get("question_id") == question_id:
            text = submitted.get("text")
        if isinstance(text, str):
            clean["learner_answer"] = text
    return clean


def verified_grade_event(data, submitted=None):
    if not isinstance(data, dict):
        return data
    clean = data.copy()
    if "mastery_grade" in data:
        clean["mastery_grade"] = verified_grade(data["mastery_grade"], submitted)
    for key in ("metadata", "tool_metadata", "data"):
        if isinstance(data.get(key), dict):
            clean[key] = verified_grade_event(data[key], submitted)
    return clean


def public_card(card):
    """Keep historical cards and handoffs limited to learner-visible fields."""
    result = {key:card[key] for key in ("question_id", "prompt", "question_type") if key in card}
    if isinstance(card.get("objective"), dict):
        result["objective"] = {key:card["objective"][key] for key in ("id", "name") if key in card["objective"]}
    if isinstance(card.get("options"), list):
        result["options"] = [{key:option[key] for key in ("label", "body") if key in option}
                             for option in card["options"] if isinstance(option, dict)]
    if isinstance(card.get("questions"), list):
        result["questions"] = [public_card(child) for child in card["questions"] if isinstance(child, dict)]
    return result


def public_products(events, submitted=None):
    """Preserve native learner cards without copying private engine state."""
    products = {}
    for event in events:
        pending = [event.get("metadata"), event.get("data")]
        while pending:
            data = pending.pop()
            if not isinstance(data, dict):
                continue
            pending.extend(data.get(k) for k in ("metadata", "tool_metadata") if isinstance(data.get(k), dict))
            selected = {key: data[key] for key in ("mastery_question", "mastery_grade", "question_paper", "research_report", "research_outline", "mastery_closed") if isinstance(data.get(key), (dict, list))}
            envelope = data.get("_visualizer_result") or data.get("visualization") or data
            if (isinstance(envelope, dict) and envelope.get("schema_version") == "deeptutor.visualization/v1"
                and isinstance(envelope.get("render_type"), str) and isinstance(envelope.get("payload"), dict) and "data" in envelope["payload"]):
                selected["visualization"] = {k: envelope[k] for k in ("schema_version", "render_type", "renderer", "payload", "presentation", "interaction", "fallback") if k in envelope}
            if data.get("outline_preview") is True:
                selected["research_outline"] = {k: data[k] for k in ("topic", "sub_topics", "research_config") if k in data}
            meta = data.get("metadata") or {}
            if meta.get("mode") == "agentic_research" and data.get("response"):
                selected["research_report"] = {k: meta[k] for k in ("topic", "partial", "failed_block_titles", "block_count", "citation_count") if k in meta}
            closed = data.get("mastery_skip_question") or {}
            if closed.get("skipped") and closed.get("question_id"):
                selected["mastery_closed"] = {"question_id": closed["question_id"], "state": "skipped"}
            for key, value in selected.items():
                if key == "mastery_question":
                    if not isinstance(value, dict):
                        continue
                    value = public_card(value)
                if key == "mastery_grade" and isinstance(value, dict):
                    value = verified_grade(value, submitted)
                    value = value.get("result") if isinstance(value.get("result"), dict) else value
                identity = str(value.get("question_id") or value.get("id") or "") if isinstance(value, dict) else ""
                products[(key, identity or json.dumps(value, sort_keys=True))] = {key: value}
    return list(products.values())


def pending_mastery_cards(message_data):
    cards = {}
    for data in message_data:
        for product in data.get("products", []):
            if product.get("mastery_question"):
                card = product["mastery_question"]
                cards[card["question_id"]] = card
            grade = product.get("mastery_grade")
            if grade and grade.get("final", True):
                cards.pop(grade.get("question_id"), None)
            if product.get("mastery_closed"):
                cards.pop(product["mastery_closed"].get("question_id"), None)
        if data.get("completed_skip"):
            cards.pop(data["completed_skip"].get("question_id"), None)
    return cards


def tutor_visible_path(detail):
    """Honor native branch picks; otherwise prefer the longest continuation."""
    nodes = detail.get("messages", [])
    if not nodes or all(m.get("parent_message_id") is None for m in nodes):
        return nodes
    children, rank = {}, {}
    for index, message in enumerate(nodes):
        if message.get("id") is None:
            continue
        identity = str(message["id"])
        rank[identity] = int(identity) if identity.isdecimal() else index
        parent = "null" if message.get("parent_message_id") is None else str(message["parent_message_id"])
        children.setdefault(parent, []).append(message)
    memo = {}

    def depth(root):
        if root in memo:
            return memo[root]
        active, stack = set(), [(root, False)]
        while stack:
            node, returning = stack.pop()
            if returning:
                memo[node] = max((1 + memo.get(str(c["id"]), 0) for c in children.get(node, [])), default=0)
                active.discard(node)
            elif node not in memo and node not in active:
                active.add(node)
                stack.append((node, True))
                stack.extend((str(c["id"]), False) for c in reversed(children.get(node, [])) if str(c["id"]) not in active)
        return memo.get(root, 0)

    current = "null"
    if not children.get(current):
        orphans = [m for m in nodes if m.get("parent_message_id") is not None and str(m["parent_message_id"]) not in rank]
        seed = min(orphans or nodes, key=lambda m: rank.get(str(m.get("id")), 0))
        current = str(seed.get("parent_message_id")) if seed.get("parent_message_id") is not None else "null"
    selected = (detail.get("preferences") or {}).get("selected_branches") or {}
    result, visited = [], set()
    while current not in visited and children.get(current):
        visited.add(current)
        candidates = children[current]
        chosen = next((c for c in candidates if str(c["id"]) == str(selected.get(current))), None)
        if chosen is None:
            chosen = max(candidates, key=lambda c: (depth(str(c["id"])), rank[str(c["id"])]))
        result.append(chosen)
        current = str(chosen["id"])
    return result


def native_messages(engine, detail):
    """Project public text and attachments; exclude reasoning and tool internals."""
    result, seen = [], {}
    source = tutor_visible_path(detail) if engine == "deeptutor" else detail.get("messages", [])
    for message in source:
        if message.get("role") not in ("user", "assistant"):
            continue
        if engine == "qwenpaw" and message.get("type") != "message":
            continue
        outer = message.get("metadata") or {}
        identity = str(outer.get("original_id") or message.get("id") or "")
        if not identity:
            continue
        meta = message_metadata(message)
        text = text_content(message)
        products = public_products(message.get("events") or []) if engine == "deeptutor" else []
        attachments = message.get("attachments") or []
        if not attachments and isinstance(message.get("content"), list):
            attachments = [p for p in message["content"] if isinstance(p, dict) and p.get("type") in ("file", "image", "audio", "video")]
        if text or attachments or products:
            projected = {"native_id": identity, "role": message["role"], "text": text,
                "client_id": meta.get("qwenpaw_client_message_id") or meta.get("alan_turn_id") or meta.get("client_submission_id"),
                "turn_id": meta.get("turn_id"), "state": (meta.get("qwenpaw_turn_state") or {}).get("status"),
                "attachments": attachments, "products": products, "parent": message.get("parent_message_id")}
            if projected["state"] == "canceled":
                projected["state"] = "cancelled"
            if identity in seen:
                result[seen[identity]] = projected
            else:
                seen[identity] = len(result)
                result.append(projected)
    return result


def recover_qwenpaw(run, detail):
    if not detail:
        return None
    rows = native_messages("qwenpaw", detail)
    payload = run.get("payload", {})
    target = payload.get("native_client_id") or run["id"]
    index = next((i for i, m in enumerate(rows) if m["role"] == "user" and
        (m["client_id"] == target or (payload.get("native_user_message") and m["native_id"] == payload["native_user_message"]))), None)
    if index is None:
        return None
    user = rows[index]
    following = []
    for message in rows[index + 1:]:
        if message["role"] == "user":
            break
        following.append(message)
    answer = next((m["text"] for m in reversed(following) if m["role"] == "assistant" and m["text"]), "")
    state = user["state"]
    if state in ("cancelled", "failed"):
        return {"state": state, "answer": answer}
    if (state == "completed" or detail.get("status") != "running") and answer:
        return {"state": "completed", "answer": answer}
    return {"state": "running", "answer": answer}


class NativeFailure(RuntimeError):
    pass


class NativeRejected(NativeFailure):
    pass


class QwenPaw:
    def __init__(self, ref):
        self.ref = ref
        self.http = httpx.AsyncClient(base_url=ref["origin"], trust_env=False,
            headers={"X-Agent-Id": ref["agent_id"]}, timeout=httpx.Timeout(1200, connect=15))

    async def close(self):
        await self.http.aclose()

    async def request(self, method, route, **kwargs):
        response = await self.http.request(method, route, **kwargs)
        response.raise_for_status()
        return response.json()

    async def resolve_chat(self):
        rows = await self.request("GET", "/api/chats", params={"user_id": self.ref["user_id"], "channel": "console"})
        chat = next((c for c in rows if c["session_id"] == self.ref["session_id"] and c["user_id"] == self.ref["user_id"]), None)
        return chat

    async def detail(self):
        chat = await self.resolve_chat()
        if not chat:
            return None
        result = await self.request("GET", "/api/chats/" + quote(chat["id"], safe=""))
        return {**result, "chat_id": chat["id"]}

    async def cancel(self, command):
        chat = await self.resolve_chat()
        if not chat:
            return False
        response = await self.request("POST", "/api/console/chat/stop", params={"chat_id": chat["id"]})
        return response.get("stopped") is True

    async def reply(self, command):
        raise NativeFailure("该原生任务不支持此回复方式")

    async def stream(self, run, prompt, recover):
        body = {"session_id": self.ref["session_id"], "user_id": self.ref["user_id"], "channel": "console"}
        if recover:
            # Reconnect never submits an empty new turn. The native route
            # replays its durable tracker or ends so persisted history is read.
            body["reconnect"] = True
        else:
            body.update(input=[{"type": "message", "role": "user", "metadata": {
                "qwenpaw_client_message_id": run["id"], "alan_turn_id": run["id"],
                "alan_conversation_id": run["conversation_id"]}, "content": [{"type": "text", "text": prompt}, *run.get("native_images", [])]}],
                request_context={"source": "alan-interactive", "alan_run_id": run["id"]})
            from .terra import enabled, MODEL
            if enabled(run.get("owner")):
                model = {"provider_id": "alan-terra", "model": MODEL}
                level = "high" if run.get("payload", {}).get("reasoning_effort") == "high" else "inherit"
                preference = {"level": level}
                existing = await self.resolve_chat()
                if existing:
                    route = "/api/chats/" + quote(existing["id"], safe="")
                    await self.request("PUT", route + "/model", json=model)
                    await self.request("PUT", route + "/thinking", json=preference)
                else:
                    body["request_context"].update(session_model=model, session_thinking=preference)
            if run.get("payload", {}).get("guide_request"):
                from .study_execution import GUIDE_TOOLS
                guide = run["payload"]["guide_request"]
                tools = (["learning_study_step"] if guide.get("page_choices") or guide.get("answer_ref")
                         else list(GUIDE_TOOLS))
                body["request_context"].update(subagent_allowed_tools=tools, subagent_skills=[])
            elif run.get("payload", {}).get("current_profile_requested"):
                # The authoritative profile already accompanies the turn. Keep
                # old ReMe summaries and workspace copies out of current preferences.
                profile_tools = [
                    "learning_plan", "learning_lessons", "learning_lesson_evidence", "learning_questions",
                    "learning_material_page", "learning_notes", "learning_create_note", "learning_edit_note",
                    "learning_assign_note", "learning_delete_note",
                    "learning_annotate_page", "learning_set_reminder", "learning_reschedule", "learning_rest",
                    "learning_report"]
                if re.search(r"导出|保存为|写入文件|生成文件|生成.{0,12}文档",run.get("text","")):
                    profile_tools.append("write_file")
                body["request_context"].update(subagent_allowed_tools=profile_tools, subagent_skills=[])
        parents, buffers, current, displayed = {}, {}, None, ""
        async with self.http.stream("POST", "/api/console/chat", json=body) as response:
            response.raise_for_status()
            yield {"kind": "admitted", "data": {"session_id": self.ref["session_id"]}}
            async for line in response.aiter_lines():
                if not line.startswith("data:"):
                    continue
                raw = line[5:].strip()
                if not raw or raw == "[DONE]":
                    continue
                event = json.loads(raw)
                if not isinstance(event, dict):
                    continue
                if event.get("object") == "message" and event.get("id"):
                    parents[event["id"]] = (event.get("type"), event.get("role"))
                    if event.get("type") == "plugin_call" and displayed:
                        displayed = ""
                        yield {"kind": "answer", "data": {"text": ""}}
                data = event.get("data")
                if event.get("type") == "data" and isinstance(data, dict) and data.get("name"):
                    yield {"kind": "tool", "data": {"name": data["name"], "state": data.get("state", "running"),
                        **({"output": data["output"]} if data.get("output") is not None else {})}}
                if event.get("object") == "content" and event.get("type") == "text" and parents.get(event.get("msg_id")) == ("message", "assistant"):
                    key = event["msg_id"]
                    if key != current:
                        current = key
                    text = event.get("text")
                    if isinstance(text, str):
                        buffers[key] = buffers.get(key, "") + text if event.get("delta") else text
                        displayed = buffers[key]
                        yield {"kind": "answer", "data": {"text": displayed}}
                if event.get("status") == "completed" and isinstance(event.get("output"), list):
                    replies = [m for m in event["output"] if m.get("type") == "message" and m.get("role") == "assistant"]
                    text = next((text_content(m) for m in reversed(replies) if text_content(m)), "")
                    yield {"kind": "terminal", "data": {"state": "completed", "answer": text}}
                    return
                if event.get("status") == "failed" or event.get("type") == "error":
                    # Persisted turn metadata distinguishes a real cancellation
                    # from a provider failure during reconciliation.
                    from .chat_retry import failure_hint
                    hint = failure_hint([event.get(k) for k in ("code", "error", "message", "data")])
                    yield {"kind": "reconcile", "data": {"failure_hint": hint}}
                    return
        yield {"kind": "reconcile", "data": {}}


class DeepTutor:
    def __init__(self, ref):
        self.ref, self.socket = ref, None
        self.http = httpx.AsyncClient(base_url=ref["origin"], trust_env=False, timeout=30)

    async def close(self):
        if self.socket:
            await self.socket.close()
        await self.http.aclose()

    async def detail(self):
        if not self.ref.get("session_id"):
            return None
        response = await self.http.get("/api/sessions/" + quote(self.ref["session_id"], safe=""))
        response.raise_for_status()
        return response.json()

    async def locate_submission(self, key):
        # Resolve the rare lost-first-ack window by the native causal ID.
        # No text matching, no resubmission, and no import of unrelated history.
        for offset in range(0, 1000, 200):
            response = await self.http.get("/api/sessions", params={"limit": 200, "offset": offset})
            response.raise_for_status()
            rows = response.json().get("sessions", [])
            for row in rows:
                response = await self.http.get("/api/sessions/" + quote(row["id"], safe=""))
                response.raise_for_status()
                detail = response.json()
                match = next((m for m in detail.get("messages", []) if m.get("role") == "user" and
                    (m.get("metadata") or {}).get("client_submission_id") == key), None)
                if match:
                    return row["id"], (match.get("metadata") or {}).get("turn_id")
            if len(rows) < 200:
                break
        return None

    async def cancel(self, command):
        await self.socket.send(json.dumps({"type": "cancel_turn", "protocol_version": "2.0", "turn_id": command["turn_id"], "command_id": command["id"]}))
        return None  # Only the native command_ack establishes acceptance.

    async def reply(self, command):
        body = {"type": "submit_user_reply", "protocol_version": "2.0", "turn_id": command["turn_id"], "command_id": command["id"]}
        data = command["data"]
        if data.get("answers"):
            body["answers"] = data["answers"]
        else:
            body["text"] = data["text"]
        await self.socket.send(json.dumps(body))
        return None

    async def stream(self, run, prompt, recover):
        origin = self.ref["origin"]
        private_quiz = bool(run.get("payload", {}).get("practice"))
        url = ("wss://" + origin[8:] if origin.startswith("https://") else "ws://" + origin[7:]).rstrip("/") + "/ws"
        async with connect(url, open_timeout=20, max_size=16 * 1024 * 1024, proxy=None) as socket:
            self.socket = socket
            if recover:
                if not run.get("native_turn"):
                    raise NativeFailure("原生任务尚未对账，未自动重复执行")
                command = {"type": "resume_from", "protocol_version": "2.0", "turn_id": run["native_turn"], "seq": run["native_seq"]}
            else:
                payload = run["payload"]
                command = {"type": "start_turn", "protocol_version": "2.0", "content": prompt,
                    "client_submission_id": run["id"], "capability": run["capability"], "language": "zh", "reply_language_override": "zh",
                    "config": payload.get("config", {}), "knowledge_bases": payload.get("knowledge_bases", []),
                    "reading_references": payload.get("reading_references", []),
                    "reading_material_id": payload.get("reading_material_id"),
                    "reading_material_revision": payload.get("reading_material_revision"),
                    "reading_viewport": payload.get("reading_viewport"),
                    # Clear the previous document when the new turn has none.
                    # An imported native table must not silently stay selected.
                    "reading_workspace_id": None}
                from .terra import enabled, MODEL
                if enabled(run.get("owner")):
                    # Select a profile for this native turn only. Never alter
                    # the default model for a different student's conversation.
                    selection = {"profile_id": "alan-terra", "model_id": MODEL}
                    if run["capability"] == "deep_research" or payload.get("reasoning_effort") == "high":
                        selection["reasoning_effort"] = "high"
                    command["llm_selection"] = selection
                for field in ("mastery_answer", "mastery_skip"):
                    if payload.get(field):
                        command[field] = payload[field]
                if payload.get("mastery_answer"):
                    # The native question already carries its rubric and sources.
                    # If native scoring falls back to turn content, it must see
                    # exactly what the student wrote, including on a page-linked turn.
                    command.update(content=payload["mastery_answer"]["text"], reading_references=[],
                                   reading_material_id=None, reading_material_revision=None, reading_viewport=None)
                if "tools" in payload:
                    command["tools"] = payload["tools"]
                if self.ref.get("session_id") and not private_quiz:
                    command["session_id"] = self.ref["session_id"]
            await socket.send(json.dumps(command, ensure_ascii=False))
            rejection_deadline = asyncio.get_running_loop().time() + 20
            answer = run.get("answer", "") if recover else ""
            admitted = (self.ref.get("session_id"), run.get("native_turn")) if recover else None
            failed_calls = set()
            async for raw in socket:
                event = json.loads(raw)
                if event.get("type") == "protocol_error":
                    if (not recover and event.get("error_code") == "start_turn_rejected" and event.get("retryable") and
                        event.get("message") == "Session already has an active or recovering turn" and asyncio.get_running_loop().time() < rejection_deadline):
                        yield {"kind": "status", "data": {"phase": "waiting_for_native_admission"}}
                        await asyncio.sleep(.3)
                        await socket.send(json.dumps(command, ensure_ascii=False))
                        continue
                    raise NativeRejected("原生任务拒绝了本次请求：" + str(event.get("error_code", "protocol_error")))
                identity = (event.get("session_id"), event.get("turn_id"))
                if all(identity) and identity != admitted:
                    admitted = identity
                    yield {"kind": "admitted", "data": {"session_id": event["session_id"], "turn_id": event["turn_id"]}}
                seq = event.get("seq") or None
                kind, data = None, {}
                if private_quiz and event.get("type") not in ("done", "command_ack"):
                    # The native content and tool traces can include the full
                    # key before a summary is available. Never accumulate them.
                    from .practice import candidate
                    batch = candidate(event)
                    if batch:
                        yield {"kind": "study_candidate", "data": batch, "seq": seq}
                    elif event.get("type") == "wait_for_input":
                        raise NativeRejected("出题条件还不完整，请补充想练习的知识点")
                    continue
                if event.get("type") == "content" and isinstance(event.get("content"), str):
                    answer += event["content"]
                    kind, data = "answer", {"text": answer}
                elif event.get("type") == "result":
                    value = event.get("metadata", {}).get("response") or event.get("content")
                    if isinstance(value, str) and value:
                        answer = value
                    kind, data = "result", {**(event.get("metadata") or {}), "response": answer}
                elif event.get("type") == "tool_call":
                    metadata = event.get("metadata") or {}
                    kind, data = "tool", {"name": metadata.get("tool_name") or metadata.get("tool") or event.get("content", ""), "state": "running"}
                elif event.get("type") == "tool_result":
                    metadata = event.get("metadata") or {}
                    call = metadata.get("call_id") or metadata.get("tool_call_id") or metadata.get("trace_id")
                    failed = tutor_tool_failed(metadata) or (call is not None and call in failed_calls)
                    waiting = tutor_waiting(metadata) if not failed else None
                    if waiting:
                        kind, data = "waiting", waiting
                    else:
                        kind, data = "tool", {"name": metadata.get("tool_name") or metadata.get("tool", ""), "state": "failed" if failed else "done", "metadata": metadata}
                elif event.get("type") == "progress" and (event.get("metadata") or {}).get("trace_kind") == "call_status":
                    metadata = event["metadata"]
                    if (metadata.get("tool_name") or metadata.get("tool")) and tutor_tool_failed(metadata):
                        call = metadata.get("call_id") or metadata.get("tool_call_id") or metadata.get("trace_id")
                        if call is not None:
                            failed_calls.add(call)
                        kind, data = "tool", {"name": metadata.get("tool_name") or metadata.get("tool", ""), "state": "failed", "metadata": metadata}
                elif event.get("type") == "progress" and public_products([event]):
                    kind, data = "product", event["metadata"]
                elif event.get("type") == "wait_for_input":
                    metadata = event.get("metadata") or {}
                    kind, data = "waiting", {"text": event.get("content", ""), "questions": (metadata.get("ask_user") or {}).get("questions", metadata.get("questions", []))}
                elif event.get("type") == "command_ack":
                    kind, data = "command_ack", {k: event.get(k) for k in ("command_id", "accepted", "message", "command_type")}
                elif event.get("type") == "done":
                    kind, data = "terminal", {"state": event.get("metadata", {}).get("status", "failed"), "answer": answer}
                elif event.get("type") == "stage_start":
                    kind, data = "status", {"phase": event.get("stage", "working")}
                elif event.get("type") == "error":
                    kind, data = "native_error", {"code": event.get("source", "native_error")}
                if kind:
                    yield {"kind": kind, "data": data, "seq": seq}
                if kind == "terminal":
                    return
        yield {"kind": "reconcile", "data": {}}
