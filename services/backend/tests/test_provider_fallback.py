"""Offline routing checks. Both upstream clients use in-memory transports."""
import asyncio
from contextlib import asynccontextmanager
import json
from types import SimpleNamespace

import httpx
import pytest

from learning import terra_gateway as gateway


@asynccontextmanager
async def router_for(primary, fallback):
    async with (
        httpx.AsyncClient(transport=httpx.MockTransport(primary)) as gpt,
        httpx.AsyncClient(transport=httpx.MockTransport(fallback)) as deepseek,
    ):
        yield gateway.ProviderRouter(gpt, deepseek)


@pytest.mark.parametrize("stream", [False, True])
def test_credit_exhaustion_preserves_input_and_retries_gpt_after_900s(monkeypatch, stream):
    now = 100
    monkeypatch.setattr(gateway, "time", SimpleNamespace(monotonic=lambda: now))
    calls = []
    data = gateway.normalize({
        "model": gateway.MODEL, "stream": stream,
        "input": [{"role": "user", "content": [
            {"type": "input_image", "image_url": "data:image/png;base64,dGVzdA=="},
            {"type": "input_text", "text": "Find this page"},
        ]}],
        "tools": [{"type": "function", "name": "find_page", "parameters": {"type": "object"}}],
    })

    async def exhausted():
        yield b'{"error":{"code":"credit_balance_exhausted"}}'

    def primary(request):
        assert request.url == gateway.UPSTREAM
        calls.append(("gpt", json.loads(request.content)))
        if len(calls) == 1:
            return httpx.Response(429, content=exhausted(), headers={"content-type": "application/json"})
        return httpx.Response(200, text="gpt")

    def fallback(request):
        assert request.url == gateway.DEEPSEEK
        calls.append(("deepseek", json.loads(request.content)))
        return httpx.Response(200, text="deepseek")

    async def run():
        nonlocal now
        async with router_for(primary, fallback) as router:
            for now, expected in [(100, b"deepseek"), (999, b"deepseek"), (1000, b"gpt")]:
                response = await router.send(data)
                assert await response.aread() == expected

    asyncio.run(run())
    assert [name for name, _ in calls] == ["gpt", "deepseek", "deepseek", "gpt"]
    original = calls[0][1]
    for name, body in calls:
        assert body["stream"] is stream
        assert body["input"] == original["input"] and body["tools"] == original["tools"]
        assert body["model"] == (gateway.FLASH if name == "deepseek" else gateway.MODEL)


def test_invalid_request_stays_on_gpt():
    def primary(request):
        return httpx.Response(400, json={"error": {"code": "invalid_request_error"}})

    async def run():
        async with router_for(primary, lambda _: pytest.fail("unexpected fallback")) as router:
            response = await router.send({"model": gateway.MODEL, "input": "test", "stream": False})
            assert response.status_code == 400
            assert response.json()["error"]["code"] == "invalid_request_error"

    asyncio.run(run())


def test_interrupted_stream_is_not_replayed():
    delta = b'data: {"type":"response.output_text.delta","delta":"hello"}\n\n'
    calls = []

    async def interrupted():
        yield delta
        raise httpx.ReadError("stream interrupted")

    def primary(request):
        calls.append(request)
        return httpx.Response(200, content=interrupted(), headers={"content-type": "text/event-stream"})

    async def run():
        async with router_for(primary, lambda _: pytest.fail("unexpected replay")) as router:
            response = await router.send({"model": gateway.MODEL, "input": "test", "stream": True})
            try:
                chunks = response.aiter_bytes()
                assert await anext(chunks) == delta
                with pytest.raises(httpx.ReadError):
                    await anext(chunks)
            finally:
                await response.aclose()

    asyncio.run(run())
    assert len(calls) == 1


def test_search_uses_only_structured_links_after_provider_failure():
    def primary(request):
        return httpx.Response(503)

    def fallback(request):
        assert str(request.url) == gateway.SEARCH_API
        assert json.loads(request.content)["query"] == "waveguide"
        return httpx.Response(200, json={
            "text": "Unverified https://unverified.invalid",
            "results": [{"url": "https://example.org/a", "title": "Source"},
                        {"url": "https://example.org/a"}, {"url": "file:///bad"}],
        })

    async def check():
        async def query():
            return {"query": "waveguide"}

        async with router_for(primary, fallback) as router:
            req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(router=router)), json=query)
            assert await gateway.search(req) == {
                "provider": "deepseek", "sources": [{"url": "https://example.org/a", "title": "Source"}],
            }

    asyncio.run(check())


@pytest.mark.parametrize("kind", ["error", "response.failed", "nonstream"])
def test_quota_in_successful_http_handshake_retries_before_output(kind, monkeypatch):
    monkeypatch.setattr(gateway, "time", SimpleNamespace(monotonic=lambda: 10))
    calls = []
    error = {"code": "credit_balance_exhausted"}

    async def opening():
        yield b'event: response.created\r\ndata: {"type":"response.created","response":{"id":"discard","output":[]}}\r\n\r\n'
        yield b'data: {"type":"response.in_pro'
        yield b'gress"}\n\ndata: '
        packet = {"error": error} if kind == "error" else {"response": {"status": "failed", "error": error}}
        yield json.dumps({"type": kind, **packet}).encode() + b"\n\n"
        pytest.fail("do not drain the failed provider after a terminal event")

    def primary(request):
        calls.append("primary")
        if kind == "nonstream":
            return httpx.Response(200, json={"status": "failed", "output": [], "error": error})
        return httpx.Response(200, content=opening(), headers={"content-type": "text/event-stream; charset=utf-8"})

    def fallback(request):
        calls.append("fallback")
        assert json.loads(request.content)["input"] == "42"
        return httpx.Response(200, text="only fallback")

    async def run():
        async with router_for(primary, fallback) as router:
            for _ in range(2):
                res = await router.send({"input": "42", "stream": kind != "nonstream"})
                assert await res.aread() == b"only fallback"
                assert router.retry_after == 910
        assert calls == ["primary", "fallback", "fallback"]

    asyncio.run(run())


@pytest.mark.parametrize("first", [
    '{"type":"response.output_text.delta","delta":"x"}',
    '{"type":"response.output_item.added","item":{"type":"function_call"}}',
    '{"type":"response.completed","response":{"status":"completed"}}',
    '{"type":"error","code":"invalid_request_error"}',
    '{"type":"unknown"}',
])
def test_never_replay_committed_or_unknown_events(first):
    start = b'event: response.created\ndata: {"type":"response.created"}\n\n'
    commit = ("data: " + first + "\n\n").encode()
    tail = b'data: {"type":"error","error":{"code":"credit_balance_exhausted"}}\n\n'
    streamed = []

    async def events():
        yield start
        yield commit
        streamed.append("tail")
        yield tail

    def primary(request):
        return httpx.Response(200, content=events(), headers={"content-type": "text/event-stream"})

    async def run():
        async with router_for(primary, lambda _: pytest.fail("stream replay")) as router:
            response = await router.send({"input": "test", "stream": True})
            assert not streamed
            assert await response.aread() == start + commit + tail
            assert router.retry_after == 0

    asyncio.run(run())


@pytest.mark.parametrize("size", [73, 32768, 500000])
@pytest.mark.parametrize("commit", [False, True])
def test_large_tool_catalog_stream(size, commit):
    tools = [{"type": "function", "name": f"lesson_{i}", "description": "a" * 1100} for i in range(46)]
    def frame(event):
        return b"data: " + json.dumps(event).encode() + b"\r\n\r\n"
    start = b"".join(frame(dict(type=kind, response={"id": "primary", "tools": tools, "output": []}))
                     for kind in ("response.created", "response.in_progress"))
    assert len(start) > 100000
    item = frame({"type": "response.output_item.added", "item": {"type": "function_call"}})
    raw = start + (item if commit else b"") + frame({"type": "error", "code": "credit_balance_exhausted"})
    backup = []
    async def chunks():
        for i in range(0, len(raw), size):
            yield raw[i:i+size]
    def primary(req):
        return httpx.Response(200, content=chunks(), headers={"content-type": "text/event-stream"})
    def fallback(req):
        backup.append(json.loads(req.content)["tools"])
        return httpx.Response(200, content=b"secondary")
    async def run():
        async with router_for(primary, fallback) as router:
            res = await router.send({"stream": True, "tools": tools, "input": "test"})
            assert await res.aread() == (raw if commit else b"secondary")
            assert backup == ([] if commit else [tools])
    asyncio.run(run())
