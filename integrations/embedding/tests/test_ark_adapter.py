"""Adapter protocol tests; actual retrieval acceptance uses the live API."""
import asyncio
import importlib.util
from pathlib import Path
import httpx
import pytest
from fastapi import HTTPException

spec=importlib.util.spec_from_file_location('ark_server',Path(__file__).resolve().parents[1]/'ark_server.py')
ark=importlib.util.module_from_spec(spec);spec.loader.exec_module(ark)


def test_batch_texts_are_not_fused_into_one_multimodal_vector():
    seen=[]
    async def transport(request):
        import json
        body=json.loads(request.content);seen.append(body)
        text=body['input'][0]['text']
        # Reverse completion order; output must still match each input.
        if text=='first':await asyncio.sleep(.01)
        return httpx.Response(200,json={'data':{'embedding':[1 if text=='first' else 2]*2048},'usage':{'total_tokens':3}})
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as client:
            slots=asyncio.Semaphore(4)
            return await asyncio.gather(*(ark.embed_one(client,'private-test-key',ark.MODEL,t,slots) for t in ['first','second']))
    rows=asyncio.run(run())
    assert [row[0][0] for row in rows]==[1,2]
    assert all(len(body['input'])==1 and body['input'][0]['type']=='text' for body in seen)
    assert all(body['dimensions']==2048 for body in seen)


def test_invalid_provider_vector_is_rejected_instead_of_fabricated():
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _:httpx.Response(200,json={'data':{'embedding':[1,2,3]}}))) as client:
            return await ark.embed_one(client,'private-test-key',ark.MODEL,'one',asyncio.Semaphore(1))
    with pytest.raises(HTTPException) as failure:asyncio.run(run())
    assert failure.value.status_code==502


def test_empty_overlarge_or_wrong_dimension_inputs_are_rejected():
    from pydantic import ValidationError
    for value in ([],[''],['x']*33,['x'*64001]):
        with pytest.raises(ValidationError):ark.Input(model=ark.MODEL,input=value)
    with pytest.raises(ValidationError):ark.Input(model=ark.MODEL,input=['x'],dimensions=512)
