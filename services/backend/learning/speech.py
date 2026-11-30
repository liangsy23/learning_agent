"""Volcengine v3 binary WebSocket protocol, mono 16 kHz PCM."""

import asyncio
import gzip
import json
import os
import struct
import wave
from uuid import uuid4

from websockets.asyncio.client import connect

ENDPOINT = "wss://openspeech.bytedance.com/api/v3/sauc/bigmodel_async"
RATE = 16000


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


async def recognize(pcm):
    headers = {
        "X-Api-Key": os.environ["SPEECH_API_KEY"],
        "X-Api-Resource-Id": os.environ["SPEECH_RESOURCE_ID"],
        "X-Api-Connect-Id": str(uuid4()),
    }
    async with connect(
        ENDPOINT, additional_headers=headers, open_timeout=12, close_timeout=3
    ) as ws:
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
                await asyncio.sleep(0.2)

        sender = asyncio.create_task(send())
        settled = {}
        try:
            while True:
                msg, last = decode(await asyncio.wait_for(ws.recv(), 30))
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
                if last:
                    return [settled[k] for k in sorted(settled)]
        finally:
            sender.cancel()
            await asyncio.gather(sender, return_exceptions=True)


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
            for row in await recognize(pcm):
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
