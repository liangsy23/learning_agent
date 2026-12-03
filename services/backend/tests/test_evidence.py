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

    attempts = []

    async def synthetic_response(pcm):
        attempts.append(len(pcm))
        if len(attempts) == 2:
            raise TimeoutError
        return [{"start_ms": 100, "end_ms": 900, "text": "示例"}]

    async def no_delay(_):
        pass

    monkeypatch.setattr(speech.asyncio, "sleep", no_delay)
    monkeypatch.setattr(speech, "recognize", synthetic_response)
    result = asyncio.run(speech.transcribe(audio))
    assert attempts == [60 * 32000, 2 * 32000, 2 * 32000]
    assert [(s["start_ms"], s["end_ms"]) for s in result] == [
        (100, 900),
        (60100, 60900),
    ]


def test_asr_can_receive_its_first_result_after_finishing_audio(monkeypatch):
    monkeypatch.setattr(speech, "FINAL_TIMEOUT", 0.05)

    class Socket:
        def __init__(self):
            self.end_sent = asyncio.Event()

        async def send(self, frame):
            if frame[1] >> 4 == 2 and frame[1] & 2:
                self.end_sent.set()

        async def recv(self):
            await self.end_sent.wait()
            result = {"result": {"utterances": [
                {"start_time": 0, "end_time": 200, "text": "示例"},
            ]}}
            return speech.packet(9, 2, 1, json.dumps(result).encode())

    async def run():
        return await speech.exchange(Socket(), bytes(12800))

    assert asyncio.run(run()) == [{"start_ms": 0, "end_ms": 200, "text": "示例"}]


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
    attempts = []

    def transport(request):
        attempts.append(request)
        return httpx.Response(503) if len(attempts) == 1 else httpx.Response(200, json=response)

    client = httpx.Client(transport=httpx.MockTransport(transport))
    monkeypatch.setattr(class_worker.time, "sleep", lambda _: None)
    monkeypatch.setattr(class_worker.httpx, "Client", lambda **kwargs: client)
    monkeypatch.setattr(class_worker, "root", tmp_path)
    monkeypatch.setenv("CLASS_MODEL_KEY", "test")
    asset = SimpleNamespace(id="lecture", name="物理.txt")
    (tmp_path / asset.id).write_text("加速度是速度的变化率")
    result = class_worker.analyze(transcript, asset, "")
    assert len(attempts) == 2
    assert [e["material_id"] for e in result] == [asset.id, None]
    assert len(result) == 2
