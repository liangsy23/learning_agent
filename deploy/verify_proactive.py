"""Run against a disposable Phase 4 database/API with the worker stopped."""

import argparse
import hashlib
import io
import json
import os
import subprocess
import sys
import time
import wave
from datetime import UTC, datetime
from uuid import uuid4

from verify_learning_chat import ROOT, Provider, student_runtime

sys.path.insert(0, str(ROOT / "services/backend"))
from learning import advice_worker as worker
from learning.classroom_schema import recordings
from learning.db import sessions


class Model(Provider):
    def _stream_completion(self):
        data = self._read_body()
        text = str(data["messages"][-1].get("content", ""))
        if "delay_minutes" not in text:
            return self._stream_text("测试摘要")
        if "速度图像的面积" in text:
            assert "加速度方向" not in text
            reason = "学生上次标记了速度图像的面积。"
            tip = "先画速度时间图，在图上标出代表位移的面积。"
        else:
            assert "加速度方向" in text
            reason = "上节课在加速度方向处标记过疑问。"
            tip = "课前回听加速度方向的原句，再试着解释速度与加速度的区别。"
        return self._stream_text(
            json.dumps(
                {
                    "action": "notify",
                    "source": 0,
                    "channel": "both",
                    "reason": reason,
                    "text": tip,
                },
                ensure_ascii=False,
            )
        )


def verify_android(device, origin, name, pw, item):
    import shlex

    args = [
        "am",
        "instrument",
        "-w",
        "-e",
        "class",
        "dev.learning.agent.AdviceTest",
        "-e",
        "origin",
        origin,
        "-e",
        "account",
        name,
        "-e",
        "password",
        pw,
        "-e",
        "message",
        item["id"],
        "dev.learning.agent.test/androidx.test.runner.AndroidJUnitRunner",
    ]
    r = subprocess.run(
        [os.getenv("ADB", "adb"), "-s", device, "shell", shlex.join(args)],
        capture_output=True,
        text=True,
        timeout=240,
        check=False,
    )
    assert "OK (1 test)" in r.stdout, r.stdout.replace(pw, "[redacted]")[-1500:]


def verify_web(web, device, origin, name, pw, item):
    from playwright.sync_api import expect, sync_playwright

    with sync_playwright() as p:
        b = p.chromium.launch(
            executable_path=os.getenv("CHROMIUM_PATH", "/usr/bin/chromium"),
            args=["--no-sandbox"],
        )
        page = b.new_page()
        page.goto(web)
        page.get_by_label("账号").fill(name)
        page.get_by_label("密码").fill(pw)
        page.get_by_role("button", name="登录", exact=True).click()
        entry = page.get_by_role("button", name="学习建议（1 条待处理）", exact=True)
        expect(entry).to_be_visible()
        entry.click()
        expect(page.get_by_text(item["body"], exact=True)).to_be_visible()
        page.get_by_text("建议依据", exact=True).click()
        assert page.locator("audio").get_attribute("src").endswith("/audio#t=1.2")
        audio = page.locator("audio")
        audio.evaluate("(media) => media.play()")
        page.wait_for_function("document.querySelector('audio').currentTime >= 1.2")
        if device:
            verify_android(device, origin, name, pw, item)
            page.reload()
            page.get_by_role("button", name="学习建议", exact=True).click()
            expect(page.get_by_text("已忽略", exact=True).first).to_be_visible()
        b.close()


def exercise_student(origin, topic, web=None, device=None):
    with student_runtime(origin, Model) as (_, _, _, client, name, pw, _, _):
        now = int(time.time())
        recent = now - 3 * 86400
        future = now + 6 * 3600
        for start in (recent, future):
            client.post(
                "/api/classroom/schedule",
                json={
                    "term": "秋",
                    "course": "大学物理",
                    "starts": datetime.fromtimestamp(start, UTC).isoformat(),
                    "ends": datetime.fromtimestamp(start + 3600, UTC).isoformat(),
                },
            ).raise_for_status()
        previous, target = client.get("/api/classroom/lessons").json()
        buf = io.BytesIO()
        with wave.open(buf, "wb") as f:
            f.setparams((1, 2, 16000, 0, "NONE", "NONE"))
            f.writeframes(bytes(4 * 32000))
        audio = buf.getvalue()
        rid = str(uuid4())
        path = "/api/classroom/recordings/" + rid
        client.put(
            path,
            json={
                "lesson_id": previous["id"],
                "sha256": hashlib.sha256(audio).hexdigest(),
                "size": len(audio),
            },
        ).raise_for_status()
        client.put(path + "/chunk?offset=0", content=audio).raise_for_status()
        with sessions.begin() as db:
            db.execute(
                recordings.update()
                .where(recordings.c.id == rid)
                .values(
                    status="ready",
                    segments=[{"start_ms": 1200, "end_ms": 3200, "text": topic}],
                    evidence=[],
                )
            )
        client.put(path + "/questions/0").raise_for_status()
        client.put(
            "/api/advice/settings", json={"quiet_from": 0, "quiet_to": 0}
        ).raise_for_status()
        with sessions.begin() as db:
            worker.discover(db, now)
        while worker.evaluate():
            pass
        with sessions.begin() as db:
            worker.publish(db, int(time.time()))
        [item] = client.get("/api/advice/inbox").json()
        assert item["kind"] == "preview" and item["citation"]["recording_id"] == rid
        assert (
            item["citation"]["kind"] == "student_question"
            and item["citation"]["start_ms"] == 1200
        )
        if web:
            verify_web(web, device, origin, name, pw, item)
        elif device:
            verify_android(device, origin, name, pw, item)
        if device:
            [updated] = client.get("/api/advice/inbox").json()
            assert updated["state"] == "ignored" and updated["acknowledged"] is not None
        client.delete("/api/classroom/lessons/" + target["id"]).raise_for_status()
        assert client.get("/api/advice/android").json() == []
        print(
            "PASS: QwenPaw decision, cited classroom segment and durable delivery",
            "Chromium" if web else "",
            "Android notification, ACK and shared action" if device else "",
        )

        return item


def verify(origin, web=None, device=None):
    first = exercise_student(origin, "加速度方向", web, device)
    second = exercise_student(origin, "速度图像的面积", web)
    assert first["course"] == second["course"] and first["body"] != second["body"]
    assert first["citation"]["recording_id"] != second["citation"]["recording_id"]
    print("PASS: two students in the same course receive distinct advice and citations")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend", required=True)
    parser.add_argument("--web")
    parser.add_argument("--device")
    args = parser.parse_args()
    verify(args.backend, args.web, args.device)
