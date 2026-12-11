"""Transcribe an explicitly finished student utterance without creating a classroom recording."""
import os
from fastapi import APIRouter, HTTPException, Request

from .auth import Principal
from .speech import RATE, recognize_with_retry

router = APIRouter(prefix="/api/agent")
# Same upload ceiling as other student audio. Speech recognition accepts minute-sized chunks.
MAX_BYTES = 64 * 1024 * 1024
MINUTE = RATE * 2 * 60


@router.post("/voice-transcript")
async def voice_transcript(request: Request, user: Principal):
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "audio/pcm":
        raise HTTPException(415, "请使用 16 kHz 单声道小端 PCM 音频")
    if not all(os.getenv(key) for key in ("SPEECH_API_KEY", "SPEECH_RESOURCE_ID")):
        raise HTTPException(503, "这个服务器还没有配置语音转写")
    audio = bytearray()
    async for chunk in request.stream():
        if len(audio) + len(chunk) > MAX_BYTES:
            raise HTTPException(413, "录音超过单次上传限制")
        audio.extend(chunk)
    if not audio or len(audio) % 2:
        raise HTTPException(422, "没有收到完整录音")
    segments = []
    try:
        for start in range(0, len(audio), MINUTE):
            segments.extend(await recognize_with_retry(bytes(audio[start:start + MINUTE]), "voice-practice", start * 500 // RATE))
    except Exception as exc:
        raise HTTPException(502, "这次转写没有完成，可以用刚才的录音重试") from exc
    text = " ".join(s["text"] for s in segments if s["text"].strip())
    if not text:
        raise HTTPException(422, "没有听清这次口述，可以再录一次")
    return {"text": text}
