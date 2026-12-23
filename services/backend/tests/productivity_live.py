"""Opt-in live providers. Always synthesize a fresh recording, never accept a file or account."""

import os
import secrets
import subprocess
import wave
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import httpx
from productivity_fixture import build_course, pdf, require_lab, seed_student

TEXT = "今天我们学习反射系数。先固定参考面和参考阻抗。实验之前，请校准参考面。下一节课学习驻波比。"


def class_files():
    sources = build_course()
    sources["slides"] = (
        "微波课件.pdf",
        pdf(43, {11: "反射系数。先固定参考面和参考阻抗。", 15: "驻波比。", 41: "实验之前，请校准参考面。"}),
    )
    return sources


def synthesize():
    import numpy as np
    import sherpa_onnx as sh

    model = Path(os.environ["ALAN_MELO_TTS"])
    vits = sh.OfflineTtsVitsModelConfig(
        model=str(model / "model.onnx"), tokens=str(model / "tokens.txt"), lexicon=str(model / "lexicon.txt")
    )
    config = sh.OfflineTtsConfig(model=sh.OfflineTtsModelConfig(vits=vits, num_threads=2))
    if not config.validate():
        raise RuntimeError("Use an isolated Melo Mandarin TTS installation")
    sound = sh.OfflineTts(config).generate(TEXT, sid=0, speed=0.93)
    samples = np.asarray(sound.samples, dtype=np.float32)
    assert len(samples) and np.isfinite(samples).all() and np.abs(samples).max() > 0
    mono = subprocess.check_output(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "f32le",
            "-ar",
            str(sound.sample_rate),
            "-ac",
            "1",
            "-i",
            "pipe:0",
            "-ar",
            "16000",
            "-f",
            "s16le",
            "pipe:1",
        ],
        input=samples.tobytes(),
    )
    out = BytesIO()
    with wave.open(out, "wb") as stream:
        stream.setparams((1, 2, 16000, 0, "NONE", ""))
        stream.writeframes(mono)
    return out.getvalue(), len(mono) // 32


def main():
    from learning.auth import hasher
    from learning.class_worker import work_once
    from learning.db import User, sessions

    require_lab()
    if not __debug__ or os.getenv("ALAN_LIVE_SYNTHETIC") != "1":
        raise RuntimeError("Explicit opt-in required for the two real providers")
    if not all(os.getenv(k) for k in ("SPEECH_API_KEY", "CLASS_MODEL_KEY", "SPEECH_RESOURCE_ID")):
        raise RuntimeError("Configure speech and classroom model credentials in the lab")
    audio, duration = synthesize()
    name, password = "demo-speech-" + uuid4().hex[:8], secrets.token_urlsafe(24)
    with sessions.begin() as db:
        db.add(User(name=name, password_hash=hasher.hash(password)))
    with httpx.Client(
        base_url=os.environ["TEST_BACKEND"], trust_env=False, timeout=60, headers={"X-Learning-Client": "1"}
    ) as api:
        student = seed_student(api, name, password, "empty", class_files(), audio=audio, queued=True)
        recording = student["recording"]
        root = "/api/classroom/lessons/" + student["lesson"]
        asset = student["files"]["slides"]
        mark = str(uuid4())
        api.put(
            root + "/marks",
            json={
                "mark_id": mark,
                "material_id": asset,
                "file_revision": asset,
                "page": 11,
                "recording_id": recording,
                "offset_ms": min(1500, duration // 2),
            },
        ).raise_for_status()

        def recording_state():
            rows = api.get("/api/classroom/recordings").raise_for_status().json()
            assert len(rows) == 1 and rows[0]["id"] == recording
            return rows[0]

        assert recording_state()["status"] == "queued"
        assert (
            api.get("/api/classroom/recordings/" + recording + "/audio").raise_for_status().content == audio
        )
        assert work_once(recording)
        heard = recording_state()
        assert heard["status"] == "transcribed", "ASR did not complete"
        segments = heard["segments"]
        assert segments and all(0 <= s["start_ms"] < s["end_ms"] <= duration + 200 for s in segments)
        print("Synthetic input:", TEXT, duration, "ms", flush=True)
        for seg in segments:
            print("ASR:", seg["start_ms"], seg["end_ms"], seg["text"], flush=True)
        assert work_once(recording)
        analyzed = recording_state()
        assert analyzed["status"] == "ready" and segments == analyzed["segments"]
        evidence = analyzed["evidence"]
        assert evidence and all(e["quote"] in segments[e["segment"]]["text"] for e in evidence)
        links = [e for e in evidence if e.get("link_id")]
        assert all(e.get("material_id") == asset and e.get("file_revision") == asset for e in links)
        print("Verified quotations:", len(evidence), "Verified slide pages:", [e["page"] for e in links])
        path = "/api/classroom/marks/" + mark + "/route"
        journey = api.post(path, json={}).raise_for_status().json()
        assert journey["mark"]["audio"] and journey["mark"]["page"] == 11
        assert not work_once(recording)
        print("PASS synthetic input -> real ASR -> classroom model -> authorized route")
        if not links:
            print("No exact slide match in the provider response.")
        # Separately hold the transcript constant. Never substitute this result for the ASR run.
        from learning.class_worker import analyze
        from learning.db import Asset

        with sessions() as db:
            slides = db.get(Asset, asset)
            assert slides.owner == student["owner"]
            fixed = analyze([{"text": TEXT, "speaker": "teacher"}], slides, "反射系数")
        pages = [e["page"] for e in fixed if e.get("material_id") == asset and e["quote"] in TEXT]
        print("Fixed transcript only, verified pages:", pages)
        assert 41 in pages


if __name__ == "__main__":
    main()
