"""Deterministic offline gateway and application telemetry, no provider access."""
import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException
from pydantic import BaseModel

from learning import local_model, terra_gateway as gateway, visual_study
from learning.usage_summary import fact_check, summarize


def send(body, response, *, chat=False):
    async def request():
        async def read_body():
            return {"model":gateway.MODEL, **body}
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _:response)) as http:
            req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(router=gateway.ProviderRouter(http, None))),json=read_body,
                                  url=SimpleNamespace(path="/v1/chat/completions" if chat else "/v1/responses"))
            result = await gateway.generate(req)
            if body.get("stream"):
                return "".join([line async for line in result.body_iterator])
            return result
    return asyncio.run(request())


def test_gateway_first_delta_terminal_usage_and_failure_samples(tmp_path,monkeypatch):
    path = tmp_path / "usage.jsonl"
    monkeypatch.setenv("ALAN_USAGE_FILE",str(path))
    clock = iter([10,10.4,16,20,21,30,32,40,42])
    monkeypatch.setattr(gateway,"time",SimpleNamespace(monotonic=lambda:next(clock)))
    body = {"input":"private","stream":True,"tools":[{"type":"function","name":"private"}]}
    packet = {"model":gateway.MODEL+"-snapshot","usage":{"input_tokens":200,
              "input_tokens_details":{"cached_tokens":50},"output_tokens":20}}
    start = "data:"+json.dumps({"type":"response.created","response":{"model":packet["model"]}})+"\n\n"
    for status in ("completed","incomplete","failed","interrupted"):
        events = start
        if status=="completed":
            events += 'data: {"type":"response.output_text.delta","delta":""}\n\n'
            events += 'data:{"type":"response.output_text.delta","delta":"private"}\n\n'
        if status!="interrupted":
            events += ("data:"+json.dumps({"type":"response."+status,"response":packet})+"\n\n")*2
        events += "data: [DONE]\n\n"
        assert send(body,httpx.Response(200,text=events)) == events
    raw = path.read_text(encoding="utf-8")
    assert "private" not in raw
    rows = [json.loads(line) for line in raw.splitlines()]
    assert [r["status"] for r in rows]==["completed","incomplete","failed","interrupted"]
    assert rows[0]["seconds"]==6 and rows[0]["first"]==.4
    result, = summarize(rows)
    assert result["requests"]==4 and result["operation"]=="tools" and result["model"]==packet["model"]
    assert result["usage_coverage"]==result["cache_coverage"]==result["failure_fraction"]==.75
    assert result["cached_fraction"]==.25 and result["status_coverage"]==1
    assert result["first_samples"]==1 and result["median_first_seconds"]==.4


def test_gateway_invalid_legacy_result_and_http_failure_count_once(tmp_path,monkeypatch):
    path = tmp_path / "usage.jsonl"
    monkeypatch.setenv("ALAN_USAGE_FILE",str(path))
    with pytest.raises(HTTPException) as error:
        send({"messages":[{"role":"user","content":"private"}]},
             httpx.Response(200,json={"status":"completed","output":[],"usage":{"input_tokens":3}}),chat=True)
    assert error.value.status_code == 502
    assert send({"input":"private"},httpx.Response(503,json={"error":{}})).status_code == 503
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert [r["operation"] for r in rows] == ["legacy","agent"]
    assert all(not r["success"] and r["first"] is None for r in rows)
    assert rows[0]["input"]==3 and rows[1]["input"] is None


def test_local_completion_counts_invalid_and_unavailable_responses(tmp_path,monkeypatch):
    path = tmp_path / "usage.jsonl"
    monkeypatch.setenv("ALAN_USAGE_FILE",str(path))
    monkeypatch.setenv("ALAN_LOCAL_MODEL_KEY","local-only")
    class Example(BaseModel):
        marker: str
    def reply(content):
        return httpx.Response(200,request=httpx.Request("POST","http://test.invalid"),json={
            "usage":{"prompt_tokens":16,"prompt_tokens_details":{"cached_tokens":12}},
            "choices":[{"message":{"content":content},"finish_reason":"stop"}]})
    attempts = iter([reply('{"marker":"current"}'),reply("{}")])
    def request(*args,**kwargs):
        response = next(attempts,None)
        if response is None:
            raise httpx.ConnectError("offline")
        return response
    monkeypatch.setattr(local_model.httpx,"post",request)
    assert local_model.complete("private",Example).marker=="current"
    with pytest.raises(ValueError):
        local_model.complete("private",Example)
    with pytest.raises(httpx.ConnectError):
        local_model.complete("private",Example)
    visual_study.measure("another","vision",{"prompt_tokens":20,"prompt_cache_hit_tokens":8},1,True)
    raw = path.read_text(encoding="utf-8")
    assert "private" not in raw and "current" not in raw
    results = {row["operation"]:row for row in summarize(map(json.loads,raw.splitlines()))}
    local = results["Example"]
    assert local["failure_fraction"] == local["usage_coverage"] == 2/3
    assert local["cached_fraction"] == .75 and local["first_samples"]==0
    assert results["vision"]["cached_fraction"]==.4


def test_fact_cases_do_not_inflate_request_counts_or_export_answers():
    metadata = dict(model="fixture",operation="vision",layer="application")
    cases = [dict(metadata,kind="answer_check",case="source_revision",answer=answer,
                  required=["R2-current"],forbidden=["R1-removed"])
             for answer in ("R2-current","R1-removed R2-current")]
    cases.append(fact_check(**metadata,case="cross_course",answer="A4311",required=["A4311"],forbidden=["B9385"]))
    rows = summarize([dict(metadata,success=True),dict(metadata,layer="gateway",success=False),*cases])
    app, gateway_row = rows
    assert app["requests"]==gateway_row["requests"]==1 and app["failure_fraction"]==0
    assert app["fact_recall"]==2/3 and app["cases"]["source_revision"]=={"samples":2,"recall":.5}
    assert app["cases"]["cross_course"]["recall"]==1 and gateway_row["fact_recall"] is None
    assert "R2-current" not in str(rows) and "A4311" not in str(rows)
    standalone, = summarize(cases)
    assert standalone["requests"]==0 and standalone["usage_coverage"] is None
