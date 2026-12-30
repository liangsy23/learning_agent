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
