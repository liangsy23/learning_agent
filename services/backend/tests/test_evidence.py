import asyncio
import json
import wave
from types import SimpleNamespace

import httpx
from learning import class_worker, speech


def test_asr_timestamp_offsets(tmp_path, monkeypatch):
    audio = tmp_path / "sample.wav"
    with wave.open(str(audio), "wb") as writer:
        writer.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        writer.writeframes(bytes(62 * 32000))

    async def synthetic_response(_):
        return [{"start_ms": 100, "end_ms": 900, "text": "示例"}]

    monkeypatch.setattr(speech, "recognize", synthetic_response)
    result = asyncio.run(speech.transcribe(audio))
    assert [(s["start_ms"], s["end_ms"]) for s in result] == [
        (100, 900),
        (60100, 60900),
    ]


def test_analyzer_checks_both_sources(tmp_path, monkeypatch):
    transcript = [{"text": "速度变化可以用加速度描述。"}]
    quote = "加速度"
    items = [
        {
            "topic": "加速度",
            "segment": 0,
            "quote": quote,
            "page": "文本",
            "page_quote": "速度的变化率",
        },
        {
            "topic": "无课件引用",
            "segment": 0,
            "quote": quote,
            "page": "文本",
            "page_quote": "不存在",
        },
        {
            "topic": "无转写依据",
            "segment": 0,
            "quote": "不存在",
            "page": "",
            "page_quote": "",
        },
    ]
    response = {"choices": [{"message": {"content": json.dumps({"items": items})}}]}
    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=response))
    )
    monkeypatch.setattr(class_worker.httpx, "Client", lambda **kwargs: client)
    monkeypatch.setattr(class_worker, "root", tmp_path)
    monkeypatch.setenv("CLASS_MODEL_KEY", "test")
    asset = SimpleNamespace(id="lecture", name="物理.txt")
    (tmp_path / asset.id).write_text("加速度是速度的变化率")
    result = class_worker.analyze(transcript, asset, "")
    assert [e["material_id"] for e in result] == [asset.id, None]
    assert len(result) == 2
