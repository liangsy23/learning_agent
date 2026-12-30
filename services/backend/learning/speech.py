"""Volcengine v3 binary WebSocket protocol, mono 16 kHz PCM."""

import asyncio
import gzip
import json
import logging
import os
import struct
import wave
from uuid import uuid4

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidStatus

ENDPOINT = "wss://openspeech.bytedance.com/api/v3/sauc/bigmodel_async"
RATE = 16000
OPEN_TIMEOUT = 12
FINAL_TIMEOUT = 30
CLOSE_TIMEOUT = 3
log = logging.getLogger(__name__)


class FinalResponseTimeout(TimeoutError):
    pass


def packet(kind, flags, encoding, data):
    payload = gzip.compress(data)
    return (
        bytes((0x11, kind << 4 | flags, encoding << 4 | 1, 0))
        + struct.pack(">I", len(payload))
        + payload
    )


def decode(raw):
    typ, flags = raw[1] >> 4, raw[1] & 15
    if typ == 15:
        raise ValueError("语音服务返回错误")
    if typ != 9:
        raise ValueError("语音服务响应类型无效")
    pos = (raw[0] & 15) * 4 + (4 if flags & 1 else 0)
    size = struct.unpack_from(">I", raw, pos)[0]
    data = raw[pos + 4 :]
    if len(data) != size:
        raise ValueError("语音服务响应不完整")
    if raw[2] & 15 == 1:
        data = gzip.decompress(data)
    return json.loads(data), bool(flags & 2)


async def receive(ws, sender):
    reader = asyncio.create_task(ws.recv())
    try:
        # The provider sends an update only when recognition changes. Silence
        # between updates is allowed while the client is still sending audio.
        if not sender.done():
            await asyncio.wait((reader, sender), return_when=asyncio.FIRST_COMPLETED)
        if not sender.done():
            return reader.result()

        finished_at = sender.result()
        try:
            async with asyncio.timeout_at(finished_at + FINAL_TIMEOUT):
                return await reader
        except TimeoutError as exc:
            raise FinalResponseTimeout("语音服务未返回最终结果") from exc
    finally:
        reader.cancel()
        await asyncio.gather(reader, return_exceptions=True)


async def exchange(ws, pcm, *, include_words=False):
    body = {
        "user": {"uid": "learning-agent"},
        "audio": {"format": "pcm", "rate": RATE, "bits": 16, "channel": 1},
        "request": {
            "model_name": "bigmodel",
            "show_utterances": True,
            "enable_punc": True,
        },
    }
    await ws.send(packet(1, 0, 1, json.dumps(body).encode()))

    async def send():
        for pos in range(0, len(pcm), 6400):
            last = pos + 6400 >= len(pcm)
            await ws.send(packet(2, 2 if last else 0, 0, pcm[pos : pos + 6400]))
            if not last:
                await asyncio.sleep(0.2)
        return asyncio.get_running_loop().time()

    sender = asyncio.create_task(send())
    settled = {}
    try:
        while True:
            msg, last = decode(await receive(ws, sender))
            result = msg.get("result") or {}
            for u in result.get("utterances", []):
                if last or u.get("definite"):
                    start, end = int(u["start_time"]), int(u["end_time"])
                    if 0 <= start < end and u["text"].strip():
                        settled[start] = {
                            "start_ms": start,
                            "end_ms": end,
                            "text": u["text"].strip(),
                        }
                        if include_words:
                            settled[start]["words"] = [
                                {k:w.get(k) for k in ("text","start_time","end_time")}
                                for w in u.get("words") or [] if isinstance(w,dict)]
            if last:
                return [settled[k] for k in sorted(settled)]
    finally:
        sender.cancel()
        await asyncio.gather(sender, return_exceptions=True)


async def recognize(pcm, *, include_words=False):
    headers = {
        "X-Api-Key": os.environ["SPEECH_API_KEY"],
        "X-Api-Resource-Id": os.environ["SPEECH_RESOURCE_ID"],
        "X-Api-Connect-Id": str(uuid4()),
    }
    stage, provider_log_id = "connect", "-"
    budget = len(pcm) / (RATE * 2) + OPEN_TIMEOUT + FINAL_TIMEOUT + CLOSE_TIMEOUT + 10
    try:
        async with asyncio.timeout(budget):
            async with connect(
                ENDPOINT,
                additional_headers=headers,
                open_timeout=OPEN_TIMEOUT,
                close_timeout=CLOSE_TIMEOUT,
            ) as ws:
                stage = "stream"
                provider_log_id = ws.response.headers.get("X-Tt-Logid", "-")
                if include_words:
                    return await exchange(ws, pcm,include_words=True)
                return await exchange(ws, pcm)
    except Exception as exc:
        if isinstance(exc, FinalResponseTimeout):
            stage = "final_response"
        log.warning(
            "speech request failed stage=%s error=%s provider_log_id=%r",
            stage, type(exc).__name__, provider_log_id[:128],
        )
        raise


async def recognize_with_retry(pcm, recording_id, offset_ms):
    for attempt in range(1, 4):
        try:
            return await recognize(pcm)
        except (OSError, ConnectionClosed, InvalidStatus) as exc:
            if isinstance(exc, InvalidStatus):
                status = exc.response.status_code
                if status not in (408, 429) and status < 500:
                    raise
            log.warning(
                "speech recording=%s offset_ms=%d attempt=%d error=%s",
                recording_id, offset_ms, attempt, type(exc).__name__,
            )
            if attempt == 3:
                raise
            await asyncio.sleep(attempt)


async def transcribe(path):
    segments = []
    with wave.open(str(path), "rb") as src:
        if (src.getframerate(), src.getnchannels(), src.getsampwidth()) != (RATE, 1, 2):
            raise ValueError("课堂音频须为 16 kHz 单声道 PCM")
        while src.tell() < src.getnframes():
            offset = src.tell() * 1000 // RATE
            pcm = src.readframes(RATE * 60)
            if not pcm:
                raise ValueError("音频不完整")
            for row in await recognize_with_retry(pcm, path.name, offset):
                segments.append(
                    {
                        **row,
                        "start_ms": row["start_ms"] + offset,
                        "end_ms": row["end_ms"] + offset,
                    }
                )
    if not segments:
        raise ValueError("没有可用的带时间戳语音")
    return segments
