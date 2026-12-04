"""Phase 5 integration check. Use a disposable migrated DB, API and two isolated DeepTutor origins."""

from android_verify import instrumentation_runner

import argparse
import hashlib
import io
import json
import os
import re
import secrets
import shlex
import subprocess
import sys
import time
import wave
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import httpx
from verify_learning_chat import ROOT, Provider, free_port, student_runtime

sys.path.insert(0, str(ROOT / "services/backend"))
from learning import advice_worker as worker
from learning.advice_schema import jobs
from learning.classroom_schema import recordings
from learning.db import sessions
from sqlalchemy import select


class Model(Provider):
    def _stream_completion(self):
        body = self._read_body()
        last = body["messages"][-1]
        prompt = str(last.get("content", ""))
        if last["role"] == "tool":
            self.server.callback = prompt
            return self._stream_text("工作空间操作已完成")
        if "delay_minutes" in prompt:
            answer = {
                "action": "notify",
                "source": 0,
                "text": "回顾力与加速度的关系",
                "reason": "上节课学生标记过疑问",
            }
        elif "学习活动。" in prompt:
            assert "name: learning-" in prompt and (
                "Force" in prompt or "力和加速度" in prompt
            )
            if '"title": "Quiz"' in prompt:
                answer = {
                    "question": "质量一定时，力加倍会怎样？",
                    "options": ["加倍", "不变", "减半"],
                    "correct": 0,
                    "explanation": "由 F=ma 可知。",
                }
            elif '"title": "Graph"' in prompt:
                answer = {
                    "edges": [{"start": "力", "relation": "改变", "end": "加速度"}]
                }
            elif '"title": "Layers"' in prompt:
                answer = {
                    "intuition": "推小车",
                    "principle": "F=ma",
                    "transfer": "比较两辆车",
                }
            elif '"title": "Followup"' in prompt:
                answer = {
                    "feedback": "你考虑了质量。",
                    "question": "如果质量也加倍呢？",
                }
            else:
                answer = {"question": "质量相同时，加速度由什么决定？"}
        elif getattr(self.server, "workspace_call", None):
            name, args = self.server.workspace_call
            return self.call_tool(name, args)
        else:
            return self._stream_text("开发验证摘要")
        return self._stream_text(json.dumps(answer, ensure_ascii=False))


def setup_class(client, asset):
    now = int(time.time())
    for start in (now - 2 * 86400, now + 5 * 3600):
        client.post(
            "/api/classroom/schedule",
            json={
                "term": "测试学期",
                "course": "大学物理",
                "starts": datetime.fromtimestamp(start, UTC).isoformat(),
                "ends": datetime.fromtimestamp(start + 3600, UTC).isoformat(),
                "material_id": asset,
                "chapter": "第二页",
            },
        ).raise_for_status()
    past, future = client.get("/api/classroom/lessons").json()
    rid = str(uuid4())
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        wav.writeframes(bytes(128000))
    audio = buf.getvalue()
    path = "/api/classroom/recordings/" + rid
    client.put(
        path,
        json={
            "lesson_id": past["id"],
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
                segments=[
                    {"start_ms": 1000, "end_ms": 3000, "text": "力和加速度成正比"}
                ],
                evidence=[
                    {
                        "segment": 0,
                        "material_id": asset,
                        "chapter": "课件 · 2",
                        "topic": "力",
                        "quote": "力和加速度成正比",
                    }
                ],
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
    assert item["citation"]["recording_id"] == rid
    return rid, future["id"]


def mobile(device, origin, name, password, mode="create"):
    args = [
        "am",
        "instrument",
        "-w",
        "-e",
        "class",
        "dev.learning.agent.WorkspaceTest",
        "-e",
        "mode",
        mode,
        "-e",
        "origin",
        origin,
        "-e",
        "account",
        name,
        "-e",
        "password",
        password,
        instrumentation_runner(device),
    ]
    result = subprocess.run(
        [os.getenv("ADB", "adb"), "-s", device, "shell", shlex.join(args)],
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert "OK (1 test)" in result.stdout, result.stdout.replace(
        password, "[redacted]"
    )[-1800:]


def browser(origin, name, password):
    from playwright.sync_api import expect, sync_playwright

    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH", "/usr/bin/chromium"), args=["--no-sandbox"])
        page = b.new_page()
        page.goto(origin)
        page.get_by_label("账号").fill(name)
        page.get_by_label("密码").fill(password)
        page.get_by_role("button", name="登录", exact=True).click()
        expect(page.locator(".desktop-brand")).to_contain_text("阿蓝")
        notes = page.request.get(origin.rstrip("/") + "/api/workspace/notes").json()
        note = next(n for n in notes if n["title"] == "手机课堂笔记")
        page.goto(origin.rstrip("/") + "/workspace?note=" + note["id"])
        page.get_by_role("button", name="编辑", exact=True).click()
        expect(page.get_by_label("笔记正文")).to_have_value("手机记录的课堂原句")
        page.get_by_label("笔记正文").fill("网页续写：核对推导")
        page.get_by_role("button", name="保存", exact=True).click()
        expect(page.locator(".desktop-paper")).to_contain_text("网页续写：核对推导")
        source = note["source"]
        page.goto(origin.rstrip("/") + "/workspace?asset=" + source["asset_id"] + "&page=2")
        expect(page.get_by_title("课件原页")).to_have_attribute("src", re.compile(r"#page=2$"))
        page.get_by_role("button", name="学习工具", exact=True).click()
        page.locator(".desktop-tool-list button").filter(has_text="图谱").click()
        page.get_by_role("button", name="开始梳理", exact=True).click()
        expect(page.locator(".concept-map")).to_contain_text("改变", timeout=60000)
        b.close()


def verify(args):
    def admin(*cmd, env):
        subprocess.run(
            [sys.executable, "-m", "learning.admin", *cmd],
            cwd=ROOT / "services/backend",
            env=env,
            check=True,
            stdout=subprocess.DEVNULL,
        )

    with student_runtime(args.backend, Model, args.dt_a) as (
        _,
        runtime,
        model,
        c,
        name,
        pw,
        owner,
        _,
    ):

        def api(method, path, **kwargs):
            r = c.request(method, "/api/workspace/" + path, **kwargs)
            r.raise_for_status()
            return r.json() if r.content else None

        for kind in ("quiz", "socratic", "layers", "graph"):
            detail = runtime.api_request(
                "GET", "/api/skills/learning-" + kind, headers={"X-Agent-Id": "default"}
            )
            assert detail["enabled"] and "name: learning-" in detail["content"]
        pdf, ppt, legacy = [
            c.post(
                "/api/files", params={"name": path.name}, content=path.read_bytes()
            ).json()["id"]
            for path in (args.pdf, args.ppt, ROOT / "deploy/fixtures/legacy.ppt")
        ]
        assert api("GET", "materials/" + pdf + "?page=1")["pages"] >= 1
        assert (
            "Force on slide two"
            in api("GET", "materials/" + legacy + "?page=2")["text"]
        )
        page = api("GET", "materials/" + ppt + "?page=2")
        assert "Force on slide two" in page["text"]
        assert c.get("/api/workspace/materials/" + ppt + "/pdf").content.startswith(
            b"%PDF-"
        )
        from learning.class_worker import material_pages
        from learning.db import Asset

        with sessions() as db:
            assert "Force on slide two" in material_pages(db.get(Asset, ppt))["2"]
        edited = api(
            "PUT",
            "annotation",
            json={
                "asset_id": ppt,
                "page": 2,
                "content": "质量一定时",
                "version": page["annotation_version"],
            },
        )
        assert edited["annotation"] == "质量一定时"
        assert (
            c.put(
                "/api/workspace/annotation",
                json={
                    "asset_id": ppt,
                    "page": 2,
                    "content": "旧批注",
                    "version": page["annotation_version"],
                },
            ).status_code
            == 409
        )
        rid, lesson = setup_class(c, ppt)
        src = {"recording_id": rid, "segment": 0, "asset_id": ppt, "page": 2}
        if args.device:
            mobile(args.device, args.backend, name, pw)
        else:
            api(
                "POST",
                "notes",
                json={
                    "id": str(uuid4()),
                    "title": "手机课堂笔记",
                    "content": "手机记录的课堂原句",
                    "source": src,
                },
            )
        [summary] = api("GET", "notes")
        path = "notes/" + summary["id"]
        first = api("GET", path)
        assert first["source"]["page"] == 2 and first["source"]["start_ms"] == 1000
        if args.web:
            browser(args.web, name, pw)
        else:
            api(
                "PUT",
                path,
                json={
                    "title": first["title"],
                    "content": "网页续写：核对推导",
                    "revision": first["revision"],
                },
            )
        if args.device:
            mobile(args.device, args.backend, name, pw, "read")
        latest = api("GET", path)
        assert latest["content"] == "网页续写：核对推导"
        assert (
            c.put(
                "/api/workspace/" + path,
                json={"title": "旧版本", "content": "", "revision": first["revision"]},
            ).status_code
            == 409
        )

        def chat(tool, params):
            model.callback = ""
            model.workspace_call = (tool, params)
            r = c.post(
                "/api/assistant/chat", json={"text": "请执行这次工作空间操作：" + tool}
            )
            r.raise_for_status()
            assert "工作空间操作已完成" in r.text and model.callback

        chat("learning_notes", {"note_id": first["id"]})
        assert "网页续写" in model.callback
        chat(
            "learning_edit_note",
            {
                "note_id": first["id"],
                "title": first["title"],
                "content": "学生授权后的修订",
                "revision": latest["revision"],
            },
        )
        assert api("GET", path)["content"] == "学生授权后的修订"
        chat("learning_material_page", {"asset_id": ppt, "page": 2})
        assert "Force on slide two" in model.callback
        chat(
            "learning_annotate_page",
            {
                "asset_id": ppt,
                "page": 2,
                "version": edited["annotation_version"],
                "content": "检查单位",
            },
        )
        assert api("GET", "materials/" + ppt + "?page=2")["annotation"] == "检查单位"
        model.workspace_call = None

        def task(kind):
            return api(
                "POST",
                "activities",
                json={"id": str(uuid4()), "kind": kind, "source": src},
            )

        quiz = task("quiz")
        assert "correct" not in quiz["product"]
        graded = api("POST", "activities/" + quiz["id"] + "/answer", json={"choice": 1})
        assert not graded["answer"]["correct"]
        with sessions.begin() as db:
            job = (
                db.execute(
                    select(jobs).where(
                        jobs.c.owner == owner, jobs.c.lesson_id == lesson
                    )
                )
                .mappings()
                .one()
            )
            assert worker.context(db, job, int(time.time()))["sources"][0][
                "practice"
            ] == {"choice": 1, "correct": False}
        soc = task("socratic")
        discussion = api(
            "POST",
            "activities/" + soc["id"] + "/reply",
            json={"turn": 0, "text": "与力有关"},
        )
        assert discussion["answer"][0]["feedback"]
        assert (
            task("layers")["product"]["transfer"] and task("graph")["product"]["edges"]
        )
        second = "ws-" + uuid4().hex[:10]
        env = dict(
            os.environ,
            ACCOUNT_PASSWORD=secrets.token_urlsafe(30),
            TOOL_TICKET=secrets.token_urlsafe(36),
        )
        admin("create-user", second, env=env)
        admin("bind", second, f"http://127.0.0.1:{free_port()}", args.dt_b, env=env)
        with httpx.Client(
            base_url=args.backend, headers={"X-Learning-Client": "1"}, trust_env=False
        ) as other:
            other.post(
                "/api/login", json={"name": second, "password": env["ACCOUNT_PASSWORD"]}
            ).raise_for_status()
            assert (
                other.get("/api/workspace/notes").json() == []
                and other.get("/api/workspace/activities").json() == []
            )
            for method, p in [
                ("GET", path),
                ("DELETE", path),
                ("GET", "materials/" + ppt),
            ]:
                assert other.request(method, "/api/workspace/" + p).status_code == 404
            assert (
                other.post(
                    "/api/workspace/activities/" + quiz["id"] + "/answer",
                    json={"choice": 0},
                ).status_code
                == 404
            )
            assert (
                other.get(
                    "/internal/runtime/workspace/notes",
                    params={"note_id": first["id"]},
                    headers={"Authorization": "Bearer " + env["TOOL_TICKET"]},
                ).status_code
                == 404
            )
        api("DELETE", path)
        assert api("GET", "notes") == []
        c.delete("/api/classroom/lessons/" + lesson).raise_for_status()
        print(
            "PASS two DeepTutor workspaces, PDF/PPTX, notes, revisions, annotations, real QwenPaw callbacks, four study activities and answer evidence",
            "Chromium" if args.web else "",
            "Android" if args.device else "",
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for field in ("backend", "dt-a", "dt-b"):
        parser.add_argument("--" + field, required=True)
    parser.add_argument(
        "--pdf", type=Path, default=ROOT / "deploy/fixtures/physics.pdf"
    )
    parser.add_argument(
        "--ppt", type=Path, default=ROOT / "deploy/fixtures/lecture.pptx"
    )
    parser.add_argument("--web")
    parser.add_argument("--device")
    verify(parser.parse_args())
