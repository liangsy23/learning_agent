"""Exercise the pinned QwenPaw runtime and a live Backend with a scripted provider."""

import argparse
import io
import json
import os
import re
import secrets
import shlex
import socket
import subprocess
import sys
import tempfile
import threading
import time
import wave
from contextlib import ExitStack, contextmanager
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from http.server import ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[1]
UP = Path(os.environ.get("LAB_UPSTREAM", "/workspace/integration-upstream")) / "QwenPaw"
sys.path.insert(0, str(UP / "tests/integration"))
from helpers import MockLLMHandler, register_mock_provider


class Provider(MockLLMHandler):
    def log_message(self, *args):
        pass

    def _stream_completion(self):
        body = self._read_body()
        names = {t["function"]["name"] for t in body.get("tools", [])}
        if "daily_write" in names and body["messages"][-1]["role"] != "tool":
            sid = re.search(r"qpsid_sha256_[a-f0-9]+", str(body["messages"]))
            if sid:
                return self.call_tool(
                    "daily_write",
                    {
                        "name": "课堂讨论",
                        "session_id": sid[0],
                        "description": "课堂问答测试摘要",
                        "content": "学生询问了最近的课次和自己标记的速度变化率问题。",
                    },
                )
        if "learning_lessons" not in names:
            return self._stream_text("摘要")
        self.server.tools = names
        messages = body.get("messages", [])
        self.server.preference_seen |= any(
            "优先举例" in str(m.get("content"))
            for m in messages
            if m["role"] == "system"
        )
        last = messages[-1]
        if last["role"] == "tool":
            raw = str(last["content"])
            if self.server.course in raw:
                return self._stream_text(self.server.answer)
            return self._stream_text("回调未返回课程")
        return self.call_tool(
            self.server.tool_call_name, getattr(self.server, "tool_arguments", {})
        )

    def call_tool(self, name, arguments):
        # The upstream fixture reuses a constant call ID. A continued conversation
        # needs fresh IDs so the runtime can distinguish this turn's tool result.
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        call = {
            "index": 0,
            "id": "call_" + uuid4().hex,
            "type": "function",
            "function": {
                "name": name,
                "arguments": json.dumps(arguments),
            },
        }
        for delta, finish in [
            ({"role": "assistant", "tool_calls": [call]}, None),
            ({}, "tool_calls"),
        ]:
            chunk = {
                "id": "chatcmpl-fixture",
                "object": "chat.completion.chunk",
                "created": 1,
                "model": "mock-model",
                "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
            }
            self.wfile.write(("data: " + json.dumps(chunk) + "\n\n").encode())
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()


class Api:
    def __init__(self, url):
        self.url = url

    def api_request(self, method, path, **kwargs):
        with httpx.Client(trust_env=False) as client:
            response = client.request(method, self.url + path, **kwargs)
            response.raise_for_status()
            return response.json()


def free_port():
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        return server.getsockname()[1]


def verify_clients(name, pw, model, course, web, device, android_origin):
    from playwright.sync_api import expect, sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=os.getenv("CHROMIUM_PATH", "/usr/bin/chromium"),
            args=["--no-sandbox"],
        )
        page = browser.new_page()
        page.goto(web)
        page.get_by_label("账号").fill(name)
        page.get_by_label("密码").fill(pw)
        page.get_by_role("button", name="登录", exact=True).click()
        expect(page.get_by_text("你标记了速度变化率。", exact=False)).to_be_visible(
            timeout=60000
        )
        composer = page.get_by_label("向学习助手提问")
        composer.fill("查询我的课堂疑问")
        page.get_by_role("button", name="课堂录音 · 0:12", exact=True).first.click()
        expect(page.locator("audio").first).to_have_attribute(
            "src", re.compile(r"/api/classroom/recordings/[^/]+/audio$")
        )
        page.wait_for_function("Math.abs(document.querySelector('audio').currentTime - 12.5) < 0.2")
        expect(composer).to_have_value("查询我的课堂疑问")
        model.answer = "网页端已查到" + course + "的疑问。"
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.get_by_text(model.answer, exact=True)).to_be_visible(timeout=90000)
        browser.close()
    print("PASS Chromium history, citation time and ask")
    if not device:
        return
    previous = model.answer
    model.answer = "手机端继续查询到同一课次的问题。"
    args = [
        "am",
        "instrument",
        "-w",
        "-e",
        "class",
        "dev.learning.agent.StudyChatTest",
        "-e",
        "origin",
        android_origin,
        "-e",
        "account",
        name,
        "-e",
        "password",
        pw,
        "-e",
        "history",
        previous,
        "-e",
        "reply",
        model.answer,
        "dev.learning.agent.test/androidx.test.runner.AndroidJUnitRunner",
    ]
    r = subprocess.run(
        [os.getenv("ADB", "adb"), "-s", device, "shell", shlex.join(args)],
        text=True,
        capture_output=True,
        timeout=260,
        check=False,
    )
    assert "OK (1 test)" in r.stdout, r.stdout.replace(pw, "[redacted]")[-2000:]
    print("PASS Android login, Web history and ask", flush=True)


@contextmanager
def student_runtime(origin, provider_type=Provider, deeptutor=None):
    with ExitStack() as stack:
        root = Path(
            stack.enter_context(tempfile.TemporaryDirectory(prefix="learning-chat-"))
        )
        port = free_port()
        qp = f"http://127.0.0.1:{port}"
        pw = secrets.token_urlsafe(24)
        ticket = secrets.token_urlsafe(36)
        name = "phase3-" + uuid4().hex[:10]
        env = dict(
            os.environ,
            ACCOUNT_PASSWORD=pw,
            TOOL_TICKET=ticket,
            LEARNING_BACKEND=origin,
            QWENPAW_WORKING_DIR=str(root / "work"),
            QWENPAW_SECRET_DIR=str(root / "secret"),
            QWENPAW_DEPENDENCY_STATE_DIR=str(root / "deps"),
            QWENPAW_BACKUP_DIR=str(root / "backup"),
            QWENPAW_RUNNING_IN_CONTAINER="true",
            NO_PROXY="127.0.0.1,localhost",
        )

        def admin(*args):
            return subprocess.check_output(
                [sys.executable, "-m", "learning.admin", *args],
                env=env,
                cwd=ROOT / "services/backend",
                text=True,
            ).strip()

        owner = admin("create-user", name)
        env["LEARNING_SUBJECT"] = owner
        admin("bind", name, qp, deeptutor or f"http://127.0.0.1:{free_port()}")
        service = subprocess.Popen(
            [
                os.getenv("LAB_QP_PYTHON", "/tmp/int-qp/bin/python"),
                str(ROOT / "integrations/qwenpaw/learning_runtime.py"),
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
            ],
            env=env,
            cwd=root,
            stdout=stack.enter_context((root / "runtime.log").open("w")),
            stderr=subprocess.STDOUT,
        )

        def stop():
            service.terminate()
            try:
                service.wait(20)
            except subprocess.TimeoutExpired:
                service.kill()
                service.wait()

        stack.callback(stop)
        api = Api(qp)
        for _ in range(180):
            if service.poll() is not None:
                raise RuntimeError("QwenPaw startup failed")
            try:
                api.api_request("GET", "/api/healthz")
                break
            except httpx.HTTPError:
                time.sleep(1)
        api.api_request(
            "POST",
            "/api/plugins/install",
            json={"source": str(ROOT / "integrations/qwenpaw")},
            timeout=90,
        )
        provider = ThreadingHTTPServer(("127.0.0.1", 0), provider_type)
        provider.tool_call_name = "learning_lessons"
        provider.tools = set()
        provider.preference_seen = False
        course = "物理-" + uuid4().hex[:6]
        provider.course = course
        provider.answer = "最近课程是" + course + "，还没有录音。"
        threading.Thread(target=provider.serve_forever, daemon=True).start()
        stack.callback(provider.server_close)
        stack.callback(provider.shutdown)
        register_mock_provider(api, f"http://127.0.0.1:{provider.server_port}/v1")
        client = stack.enter_context(
            httpx.Client(
                base_url=origin,
                trust_env=False,
                timeout=180,
                headers={"X-Learning-Client": "1"},
            )
        )
        client.post(
            "/api/login", json={"name": name, "password": pw}
        ).raise_for_status()
        yield root, api, provider, client, name, pw, owner, course


def verify(origin, web=None, device=None, android_origin=None):
    with student_runtime(origin) as (
        root,
        api,
        provider,
        client,
        name,
        pw,
        owner,
        course,
    ):
        start = datetime.now(UTC) - timedelta(hours=2)
        client.post(
            "/api/classroom/schedule",
            json={
                "term": "秋",
                "course": course,
                "starts": start.isoformat(),
                "ends": (start + timedelta(hours=1)).isoformat(),
            },
        ).raise_for_status()
        client.put(
            "/api/assistant/preference", json={"text": "优先举例"}
        ).raise_for_status()
        assert client.get("/api/assistant/preference").json()["text"] == "优先举例"
        question = "我最近一节课是什么？录音保存了吗？"
        r = client.post("/api/assistant/chat", json={"text": question})
        r.raise_for_status()
        events = [json.loads(line) for line in r.iter_lines()]
        assert events[-1].get("message", {}).get("text") == provider.answer, [
            e["event"] for e in events
        ]
        assert any(e["event"] == "status" and e["phase"] == "answering" for e in events)
        assert all(e["event"] in {"status", "done"} for e in events)
        assert not (
            {"execute_shell_command", "read_file", "write_file"} & provider.tools
        )
        token = client.post(
            "/api/login?mobile=true", json={"name": name, "password": pw}
        ).json()["token"]
        client.cookies.clear()
        history = client.get(
            "/api/assistant/history", headers={"Authorization": "Bearer " + token}
        )
        history.raise_for_status()
        assert [m["text"] for m in history.json()["messages"]] == [
            question,
            provider.answer,
        ], history.json()
        assert provider.preference_seen, "Saved preference missing from model context"
        client.headers["Authorization"] = "Bearer " + token
        lesson = client.get("/api/classroom/lessons").json()[0]["id"]
        # Explicit Phase 2 transcript fixture; provider/ASR quality is tested separately.
        sys.path.insert(0, str(ROOT / "services/backend"))
        from learning.classroom_schema import recordings
        from learning.db import sessions

        rid = str(uuid4())
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as audio:
            audio.setparams((1, 2, 16000, 0, "NONE", "NONE"))
            audio.writeframes(bytes(15 * 32000))
        sample = buffer.getvalue()
        audio_path = "/api/classroom/recordings/" + rid
        client.put(
            audio_path,
            json={
                "lesson_id": lesson,
                "size": len(sample),
                "sha256": sha256(sample).hexdigest(),
            },
        ).raise_for_status()
        client.put(
            audio_path + "/chunk", params={"offset": 0}, content=sample
        ).raise_for_status()
        asset = client.post(
            "/api/files", params={"name": "力学.txt"}, content="速度变化率".encode()
        ).json()["id"]
        with sessions.begin() as db:
            db.execute(
                recordings.update()
                .where(recordings.c.id == rid)
                .values(
                    status="ready",
                    segments=[
                        {"text": "速度变化率", "start_ms": 12500, "end_ms": 14000}
                    ],
                    evidence=[
                        {
                            "segment": 0,
                            "topic": "加速度",
                            "quote": "速度变化率",
                            "chapter": "第一章",
                            "material_id": asset,
                            "material_quote": "速度变化率",
                        }
                    ],
                )
            )
        client.put(audio_path + "/questions/0").raise_for_status()
        provider.tool_call_name = "learning_questions"
        provider.answer = "你标记了速度变化率。[来源:" + rid + ":0]"
        r = client.post("/api/assistant/chat", json={"text": "我标记过哪些疑问？"})
        r.raise_for_status()
        msg = json.loads(r.text.splitlines()[-1])["message"]
        assert msg["sources"] and msg["sources"][0]["start_ms"] == 12500, msg
        past = client.get("/api/assistant/history").json()["messages"]
        assert past[-1] == msg, (past[-1], msg)
        provider.tool_call_name = "learning_lesson_evidence"
        provider.tool_arguments = {"lesson_id": lesson}
        provider.answer = "老师讲到了加速度。[来源:" + rid + ":0]"
        r = client.post("/api/assistant/chat", json={"text": "老师讲到哪里了？"})
        r.raise_for_status()
        source = json.loads(r.text.splitlines()[-1])["message"]["sources"][0]
        assert source["material_id"] == asset and source["chapter"] == "第一章"
        assert (
            client.get("/api/files/" + source["material_id"]).content
            == "速度变化率".encode()
        )
        assert (
            client.get(
                "/api/classroom/recordings/" + source["recording_id"] + "/audio"
            ).content
            == sample
        )
        provider.tool_arguments = {}
        provider.tool_call_name = "learning_questions"
        if web:
            verify_clients(
                name, pw, provider, course, web, device, android_origin or origin
            )
        turns = client.get("/api/assistant/history").json()["messages"]
        for i in range(sum(row["role"] == "user" for row in turns), 5):
            r = client.post(
                "/api/assistant/chat", json={"text": f"第{i + 1}轮：再看课堂疑问"}
            )
            r.raise_for_status()
            assert json.loads(r.text.splitlines()[-1])["event"] == "done"
        daily = root / "work" / "workspaces" / "default" / "memory"
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and not list(daily.rglob("课堂讨论.md")):
            time.sleep(0.3)
        notes = list(daily.rglob("课堂讨论.md"))
        assert notes, "ReMe did not persist the scripted summary"
        note = api.api_request(
            "GET",
            "/api/workspace/memory/" + str(notes[0].relative_to(daily)),
            params={"section": "daily"},
        )
        assert "速度变化率问题" in note["content"]
        print(
            "PASS: real runtime, signed tool callback, streaming, shared history, grounded source, ReMe preference in prompt and persisted summary"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend", default="http://127.0.0.1:8010")
    parser.add_argument("--web", help="Also verify the browser UI at this origin")
    parser.add_argument(
        "--device",
        help="Continue the Web conversation on this preinstalled Android test device",
    )
    parser.add_argument(
        "--android-origin", help="Backend origin reachable from the device"
    )
    args = parser.parse_args()
    if args.device and not args.web:
        parser.error("--device requires --web")
    verify(args.backend, args.web, args.device, args.android_origin)
