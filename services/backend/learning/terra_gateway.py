"""Private Responses gateway for the Alan runtime and legacy image consumers.

Run separately from the public ASGI app. Bind only to the private Docker bridge.
The OpenAI key is mounted here alone. Clients authenticate with an internal key.
"""
from contextlib import AsyncExitStack, asynccontextmanager
import hmac
import json
import logging
import os
from pathlib import Path
import time
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
import httpx

MODEL = "gpt-6.1-terra"
UPSTREAM = "https://api.openai.com/v1/responses"
log = logging.getLogger("uvicorn.error")


def secret(name):
    file = os.getenv(name + "_FILE")
    value = Path(file).read_text(encoding="utf-8").strip() if file else os.getenv(name, "").strip()
    if len(value) < 32:
        raise RuntimeError(f"Missing {name}")
    return value


DEEPSEEK = "https://api.deepseek.com/responses"
FLASH = "deepseek-flash"
SEARCH_API = "https://api.deepseek.com/v1/tools/search"


def deepseek_request(data):
    if data.get("previous_response_id"):
        raise HTTPException(503, "A stored provider conversation cannot be transferred")
    body = {**data, "model": FLASH}
    for key in ("include", "prompt_cache_key", "prompt_cache_retention", "service_tier", "safety_identifier"):
        body.pop(key, None)
    items = body.get("input")
    if isinstance(items, list):
        # Never forward provider-specific reasoning or opaque item references.
        if any(isinstance(item, dict) and item.get("type") == "item_reference" for item in items):
            raise HTTPException(503, "A stored provider item cannot be transferred")
        body["input"] = [item for item in items if not isinstance(item, dict) or item.get("type") != "reasoning"]
    effort = (body.get("reasoning") or {}).get("effort")
    if effort:
        body["reasoning"] = {"effort": {"minimal": "low", "medium": "high", "xhigh": "max"}.get(effort, effort)}
    return body


_EXHAUSTED = {"credit_balance_exhausted", "insufficient_quota", "billing_hard_limit_reached"}
_RETRY = {"rate_limit_exceeded", "rate_limit_error", "server_error", "service_unavailable",
          "overloaded_error", "timeout", "request_timeout", "invalid_api_key"}


def _wait_for(error):
    if isinstance(error, dict):
        for key in ("code", "type"):
            code = error.get(key)
            if isinstance(code, str):
                if code in _EXHAUSTED:
                    return 900
                if code in _RETRY:
                    return 20
    return 0


def _before_output(event):
    """None means initial metadata. Zero commits to this stream, including unknown events."""
    if not isinstance(event, dict):
        return 0
    kind = event.get("type")
    response = event.get("response") or {}
    if not isinstance(response, dict) or response.get("output") or event.get("output"):
        return 0
    if kind in ("error", "response.failed") or event.get("status") == "failed":
        return _wait_for(event.get("error") or response.get("error") or event)
    if kind in ("response.created", "response.queued", "response.in_progress", "ping"):
        return None
    return 0


class _BufferedStart(httpx.AsyncByteStream):
    """Return the inspected bytes and the live iterator exactly once."""
    def __init__(self, upstream, initial, remainder):
        self.upstream, self.initial, self.remainder = upstream, initial, remainder

    async def __aiter__(self):
        for chunk in self.initial:
            yield chunk
        async for chunk in self.remainder:
            yield chunk

    async def aclose(self):
        await self.upstream.aclose()


async def _inspect_start(res):
    # Streaming Responses may open with HTTP 200 and only then report a
    # billing error. Do not mix providers' IDs, tool calls or text deltas.
    chunks = res.aiter_bytes()
    # response.created and response.in_progress may each include the entire
    # tool catalog. Inspect complete data lines regardless of TCP framing.
    # A single growing buffer also bounds the number of objects for tiny chunks.
    opening = bytearray()
    line_start = 0
    decision = None
    try:
        async for chunk in chunks:
            search = len(opening)
            opening.extend(chunk)
            while (end := opening.find(b"\n", search)) != -1:
                start, line_start = line_start, end + 1
                search = line_start
                if not opening.startswith(b"data:", start, end):
                    continue
                try:
                    decision = _before_output(json.loads(opening[start + 5:end]))
                except (ValueError, RecursionError):
                    decision = 0
                if decision is not None:
                    break
            if decision is not None:
                break
            if len(opening) > 8 * 1024 * 1024:
                # Fail closed rather than treating excessive transport metadata
                # as a successfully started answer.
                raise HTTPException(502, "Invalid response stream preamble")
        if decision is None:
            raise httpx.RemoteProtocolError("Model closed stream before output")
        if decision:
            await res.aclose()
            return decision, None
        initial = (bytes(opening),)
        # aiter_bytes already decoded content-encoding.
        headers = {k: v for k, v in res.headers.items() if k not in ("content-encoding", "content-length")}
        return 0, httpx.Response(res.status_code, headers=headers, request=res.request,
                                 stream=_BufferedStart(res, initial, chunks))
    except BaseException:
        await res.aclose()
        raise


class ProviderRouter:
    """Fail over before emitting a response. Never replay a started stream."""

    def __init__(self, primary, fallback):
        self.primary = primary
        self.fallback = fallback
        self.retry_after = 0.0

    async def send(self, data, *, timeout=240):
        async def post(client, url, body):
            req = client.build_request("POST", url, json=body, timeout=httpx.Timeout(timeout, connect=15))
            return await client.send(req, stream=bool(body.get("stream")))

        if self.fallback is None:
            return await post(self.primary, UPSTREAM, data)
        if time.monotonic() >= self.retry_after:
            wait = 20
            try:
                res = await post(self.primary, UPSTREAM, data)
                status = res.status_code
                if status in (401, 402, 408, 429) or status >= 500:
                    try:
                        if status == 402:
                            wait = 900
                        elif status == 429:
                            detail = json.loads(await res.aread()).get("error") or {}
                            wait = _wait_for(detail) or wait
                    except (ValueError, AttributeError):
                        pass
                    finally:
                        await res.aclose()
                elif status == 200 and data.get("stream") and "text/event-stream" in res.headers.get("content-type", "").lower():
                    wait, stream = await _inspect_start(res)
                    if not wait:
                        return stream
                    status = "stream_unavailable"
                elif status == 200 and not data.get("stream") and "application/json" in res.headers.get("content-type", ""):
                    try:
                        wait = _before_output(res.json()) or 0
                    except ValueError:
                        wait = 0
                    if not wait:
                        return res
                    await res.aclose()
                    status = "response_unavailable"
                else:
                    return res
            except httpx.TransportError:
                status = "transport"
            self.retry_after = max(self.retry_after, time.monotonic() + wait)
            log.warning("Primary unavailable status=%s, using DeepSeek for %ss", status, wait)
        if any(t.get("type") == "web_search" for t in data.get("tools") or []):
            # Responses search may return generated text without machine-readable sources.
            return await post(self.fallback, SEARCH_API, {"query": data["input"], "count": 8})
        return await post(self.fallback, DEEPSEEK, deepseek_request(data))


@asynccontextmanager
async def lifespan(app):
    app.state.access = "Bearer " + secret("ALAN_GATEWAY_TOKEN")
    async with AsyncExitStack() as stack:
        async def provider(key, proxy=None):
            return await stack.enter_async_context(httpx.AsyncClient(
                headers={"authorization": "Bearer " + secret(key)},
                trust_env=False, follow_redirects=False, proxy=proxy,
            ))
        primary = await provider("ALAN_OPENAI_KEY", os.getenv("ALAN_OPENAI_PROXY") or None)
        fallback = None
        if os.getenv("ALAN_DEEPSEEK_KEY_FILE") or os.getenv("ALAN_DEEPSEEK_KEY"):
            fallback = await provider("ALAN_DEEPSEEK_KEY")
        app.state.router = ProviderRouter(primary, fallback)
        yield


async def authorize(request: Request):
    if not hmac.compare_digest(request.headers.get("authorization", "").encode(), request.app.state.access.encode()):
        raise HTTPException(401, "Unauthorized")


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None,
              dependencies=[Depends(authorize)])


def normalize(body):
    if body.get("model") != MODEL:
        raise HTTPException(400, "Unsupported model")
    data = dict(body)
    data["store"] = False
    for key in ("temperature", "top_p", "frequency_penalty", "presence_penalty", "max_tokens",
                "max_completion_tokens", "thinking", "stream_options"):
        data.pop(key, None)
    # Function results are executed by the authenticated application, never here.
    if any(t.get("type") != "function" for t in data.get("tools") or []):
        raise HTTPException(400, "Unsupported tool")
    return data


def chat_request(body):
    """Convert our nonstreaming classroom and image requests only."""
    if body.get("stream") or body.get("tools"):
        raise HTTPException(400, "Use the Responses endpoint for tools and streaming")
    items = []
    for message in body.get("messages", []):
        content = message["content"]
        if isinstance(content, list):
            parts = []
            for part in content:
                if part["type"] == "image_url":
                    image = part["image_url"]["url"]
                    if not image.startswith("data:image/"):
                        raise HTTPException(400, "Expected inline image")
                    parts.append({"type": "input_image", "image_url": image})
                elif part["type"] == "text":
                    parts.append({"type": "input_text", "text": part["text"]})
                else:
                    raise HTTPException(400, "Unsupported content")
            content = parts
        items.append({"role": message["role"], "content": content})
    result = {"model": body.get("model"), "input": items,
              "reasoning": {"effort": body.get("reasoning_effort", "medium")}}
    fmt = body.get("response_format") or {}
    if fmt.get("type") == "json_schema":
        result["text"] = {"format": {"type": "json_schema", **fmt["json_schema"]}}
    elif fmt.get("type") == "json_object":
        result["text"] = {"format": {"type": "json_object"}}
    return normalize(result)


def chat_result(packet):
    text = "".join(part["text"] for item in packet.get("output", []) if item.get("type") == "message"
                   for part in item.get("content", []) if part.get("type") == "output_text")
    if not text or packet.get("status") != "completed":
        raise HTTPException(502, "Incomplete model response")
    usage = packet.get("usage") or {}
    return {"id": packet["id"], "model": packet["model"], "object": "chat.completion",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": text}}],
            "usage": {"prompt_tokens": usage.get("input_tokens"),
                      "completion_tokens": usage.get("output_tokens"), "total_tokens": usage.get("total_tokens"),
                      "prompt_tokens_details": usage.get("input_tokens_details"),
                      "completion_tokens_details": usage.get("output_tokens_details")}}


@app.get("/v1/models")
def models():
    return {"object": "list", "data": [{"id": MODEL, "object": "model", "owned_by": "openai"}]}


def search_sources(packet):
    # Accept only links actually emitted by the hosted search tool, never URLs
    # parsed out of generated prose. The research reader verifies each document.
    docs = []
    for item in packet.get("output", []):
        if item.get("type") == "web_search_call" and item.get("status") == "completed":
            docs.extend(item.get("action", {}).get("sources") or [])
    if not docs:
        return []
    urls = {d.get("url") for d in docs}
    citations = [a for m in packet["output"] if m.get("type") == "message"
                 for p in m.get("content", []) for a in p.get("annotations", [])
                 if a.get("type") == "url_citation" and a.get("url") in urls]
    return source_links(citations + docs)


def source_links(docs):
    seen = set()
    results = []
    for doc in docs:
        url = doc.get("url") or ""
        try:
            parsed = urlsplit(url)
            if not parsed.hostname or parsed.username or parsed.scheme not in ("https", "http"):
                continue
        except ValueError:
            continue
        if url not in seen:
            seen.add(url)
            results.append({"url": url, "title": (doc.get("title") or parsed.hostname)[:320]})
    return results


@app.post("/v1/search")
async def search(request: Request):
    from fastapi import HTTPException
    body = await request.json()
    query = body.get("query") if isinstance(body, dict) else None
    if not isinstance(query, str) or not query.strip() or len(query) > 3000:
        raise HTTPException(422, "Invalid query")
    started = time.monotonic()
    try:
        r = await request.app.state.router.send({
            "model": MODEL, "store": False, "reasoning": {"effort": "low"},
            "tools": [{"type": "web_search"}], "tool_choice": "required",
            "include": ["web_search_call.action.sources"],
            "instructions": "Search once using the query. Cite up to five original sources. Return only their titles and citations.",
            "input": query,
        }, timeout=45)
        packet = r.raise_for_status().json()
        if str(r.request.url) == SEARCH_API:
            sources = source_links(packet["results"])
            packet = {"model": "deepseek-search", "status": "completed"}
        else:
            sources = search_sources(packet)
        report(packet, started, "search", "low")
        return {"sources": sources, "provider": "deepseek" if str(r.request.url) == SEARCH_API else "openai"}
    except (ValueError, TypeError, KeyError, AttributeError, httpx.HTTPError):
        report({"status":"failed"},started,"search","low")
        raise HTTPException(502, "Search unavailable") from None


def report(packet, started, route, effort, first=None):
    usage = packet.get("usage")
    usage = usage if isinstance(usage,dict) else {}
    details = usage.get("input_tokens_details")
    def numeric(value):
        return value if type(value) is int and value>=0 else None
    cached = numeric(details.get("cached_tokens")) if isinstance(details,dict) else None
    model = packet.get("model")
    if not isinstance(model,str) or not model.startswith((MODEL + "-", FLASH, "deepseek-search")) or len(model)>128:
        model = MODEL
    status = packet.get("status")
    if status not in ("completed","failed","incomplete","cancelled","interrupted"):
        status = "failed"
    row = dict(layer="gateway", model=model, operation=route, status=status, success=status=="completed",
               seconds=round(time.monotonic()-started,3), first=first,
               input=numeric(usage.get("input_tokens")), output=numeric(usage.get("output_tokens")), cached=cached)
    # Same opt-in sink as the visual reader. No identity, text or media.
    if path := os.getenv("ALAN_USAGE_FILE"):
        try:
            with Path(path).open("a",encoding="utf-8") as stream:
                stream.write(json.dumps(row)+"\n")
        except OSError:
            log.warning("Usage log unavailable")
    log.info("Terra route=%s model=%s effort=%s status=%s seconds=%.2f input=%s cached=%s output=%s",
             route, model, effort, status, row["seconds"], row["input"], cached, row["output"])


@app.post("/v1/chat/completions")
@app.post("/v1/responses")
async def generate(request: Request):
    start = time.monotonic()
    chat = request.url.path.endswith("completions")
    try:
        raw = await request.json()
        data = chat_request(raw) if chat else normalize(raw)
    except (KeyError, TypeError, ValueError, AttributeError):
        raise HTTPException(400, "Invalid model input") from None
    stream = bool(data.get("stream"))
    effort = (data.get("reasoning") or {}).get("effort", "default")
    scenario = "legacy" if chat else "agent"
    items=data.get("input")
    if isinstance(items,list) and any(isinstance(item,dict) and isinstance(item.get("content"),list) and
        any(isinstance(part,dict) and part.get("type")=="input_image" for part in item["content"]) for item in items):
        scenario="vision"
    elif data.get("tools"):
        scenario="tools"
    try:
        res = await request.app.state.router.send(data)
    except httpx.HTTPError:
        report({"status":"failed"},start,scenario,effort)
        raise HTTPException(502, "Model connection failed") from None
    selected = FLASH if res.request.url.host == "api.deepseek.com" else MODEL
    if res.is_error:
        report({"status":"failed", "model":selected},start,scenario,effort)
        try:
            error = json.loads(await res.aread()).get("error") or {}
        except (ValueError, AttributeError):
            error = {}
        finally:
            await res.aclose()
        # No provider message: some include credentials or material.
        code = error.get("code")
        log.warning("Terra error status=%s type=%s param=%s", res.status_code, code, error.get("param"))
        return JSONResponse({"error": {"message": "Model request failed", "code": code,
                                       "param": error.get("param"), "type": error.get("type")}},
                            status_code=res.status_code)
    if stream:
        async def events():
            first=None
            reported=False
            model=selected
            terminal={"response.completed":"completed","response.failed":"failed",
                      "response.incomplete":"incomplete","response.cancelled":"cancelled","error":"failed"}
            try:
                async for line in res.aiter_lines():
                    if not reported and line.startswith("data:"):
                        try:
                            event = json.loads(line[5:])
                        except ValueError:
                            event = None
                        if isinstance(event,dict) and isinstance(event.get("type"),str):
                            kind = event["type"]
                            packet = event.get("response")
                            if isinstance(packet,dict):
                                model = packet.get("model") or model
                            if kind in terminal:
                                status = terminal[kind]
                                if not isinstance(packet,dict):
                                    packet, status = {}, "failed"
                                report({**packet,"model":model,"status":status},start,scenario,effort,first)
                                reported = True
                            elif kind=="response.output_text.delta" and first is None:
                                if isinstance(event.get("delta"),str) and event["delta"]:
                                    first=round(time.monotonic()-start,3)
                    yield line + "\n"
            finally:
                if not reported:
                    report({"status":"interrupted","model":model},start,scenario,effort,first)
                await res.aclose()
        return StreamingResponse(events(), media_type="text/event-stream")
    try:
        packet = res.json()
        if not isinstance(packet,dict):
            raise ValueError
    except ValueError:
        report({"status":"failed"},start,scenario,effort)
        raise HTTPException(502,"Invalid model response") from None
    try:
        result = chat_result(packet) if chat else packet
    except (HTTPException, KeyError, TypeError, AttributeError):
        status = "incomplete" if packet.get("status") == "incomplete" else "failed"
        report({**packet, "status":status},start,scenario,effort)
        raise HTTPException(502, "Incomplete model response") from None
    report(packet, start, scenario, effort)
    return result
