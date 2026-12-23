"""Loopback-only QwenPaw protocol fixture. No learning endpoint, grade or reader is mocked."""

import asyncio
import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

import httpx
from productivity_fixture import require_lab
from sqlalchemy import select, update

from learning import agent_store, agent_worker
from learning.agent_schema import runs
from learning.db import Binding, User, sessions

OFFSET = int(os.getenv("ALAN_DEMO_PORT_OFFSET", "0"))
if not 0 <= OFFSET <= 49000:
    raise ValueError("Invalid local port offset")
PORTS = {
    profile: (model + OFFSET, reader + OFFSET)
    for profile, model, reader in (
        ("independent", 15477, 15475),
        ("helped", 15479, 15478),
        ("empty", 15481, 15480),
    )
}
NATURAL = "我只有十五分钟，这道匹配题从哪里开始？"


def runtime_answer(payload, prompt):
    # The fixture only verbalises the real model input; it never looks at names or database rows.
    if payload["session_id"].startswith("alan-internal-transfer-review-"):
        return '{"corrections":[]}'
    if payload["request_context"].get("source") == "workspace" and payload["session_id"].startswith("study-"):
        material = json.loads(prompt.splitlines()[-1])
        if (
            "第3题" not in material["excerpt"]
            or "第4题" in material["excerpt"]
            or material["action"] != "read"
        ):
            raise ValueError("Practice must be restricted to the specified step")
        return json.dumps(
            {
                "question": "阻抗圆图上等电阻圆 0.9 与电抗弧 −0.4 相交，读出归一化阻抗。",
                "options": ["0.9−j0.4", "0.9+j0.4", "0.4−j0.9"],
                "correct": 0,
                "explanation": "先定位电阻圆，再看电抗弧位于下半平面，所以虚部为负。",
            },
            ensure_ascii=False,
        )
    if payload["request_context"].get("source") == "alan-interactive":
        if '"stage": "skip"' in prompt:
            return "从变化条件开始。先看当前负载，选择串联补偿的方向。"
        if '"stage": "probe"' in prompt:
            return "先独立读一个新点位，再接回当前题。"
        return "可以先核对题目给出的条件。"
    raise ValueError("unhandled synthetic model request")


@contextmanager
def protocol(port, owner, responder=runtime_answer):
    trace, mirror = [], {}

    class Boundary(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, value, status=200, stream=False):
            raw = json.dumps(value, ensure_ascii=False).encode()
            if stream:
                raw = b"data: " + raw + b"\n\ndata: [DONE]\n\n"
            self.send_response(status)
            self.send_header("Content-Type", "text/event-stream" if stream else "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            path = self.path.partition("?")[0]
            if path in ("/api/chats", "/api/cron/jobs"):
                self.send([])
            elif path == "/api/skills/learning-quiz":
                self.send({"enabled": True, "content": "只生成一道可以独立判分的单选题。"})
            elif path in mirror:
                self.send(mirror[path])
            else:
                self.send({}, 404)

        def do_PUT(self):
            path = self.path.partition("?")[0]
            if not path.startswith("/api/workspace/memory/alan-history/" + owner + "/"):
                return self.send({}, 403)
            mirror[path] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            return self.send({})

        def do_POST(self):
            if self.path != "/api/console/chat":
                return self.send({}, 404)
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if not payload.get("user_id", "").endswith(owner):
                return self.send({}, 403)
            prompt = payload["input"][0]["content"][0]["text"]
            try:
                reply = responder(payload, prompt)
            except ValueError:
                return self.send({}, 422)
            trace.append((payload["session_id"], prompt))
            self.send(
                dict(
                    status="completed",
                    output=[dict(type="message", role="assistant", content=[dict(type="text", text=reply)])],
                ),
                stream=True,
            )

    server = ThreadingHTTPServer(("127.0.0.1", port), Boundary)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield trace
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def connect(account, profile):
    model, reader = PORTS[profile]
    origin, tutor = [f"http://127.0.0.1:{port}" for port in (model, reader)]
    with sessions.begin() as db:
        student = db.get(User, account["owner"])
        if not (
            student and student.name == account["name"] and student.name.startswith("demo-" + profile + "-")
        ):
            raise RuntimeError("Not the seeded user")
        binding = db.get(Binding, student.id)
        if binding:
            if (binding.qwenpaw, binding.deeptutor) != (origin, tutor):
                raise RuntimeError("Existing binding does not belong to this isolated demo")
        else:
            db.add(
                Binding(
                    owner=student.id,
                    qwenpaw=origin,
                    deeptutor=tutor,
                    tool_digest=sha256(uuid4().bytes).hexdigest(),
                )
            )
    return model


@contextmanager
def demo_services(root: Path, responder=runtime_answer):
    require_lab()
    accounts = json.loads((root / "students.json").read_text())
    with ExitStack() as stack:
        traces = {}
        for profile in PORTS:
            account = accounts[profile]
            model = connect(account, profile)
            traces[profile] = stack.enter_context(protocol(model, account["owner"], responder))
        yield accounts, traces


@contextmanager
def logged_in(root, account):
    require_lab()
    with httpx.Client(
        base_url="http://127.0.0.1:8010/api/", trust_env=False, timeout=50, headers={"X-Learning-Client": "1"}
    ) as client:
        client.post(
            "login", json=dict(name=account["name"], password=(root / "password").read_text())
        ).raise_for_status()
        yield client


def execute(account, key):
    """Lease only this submitted test turn. Never take work from a different test."""
    require_lab()
    stamp, lease = agent_store.now_ms(), str(uuid4())
    with sessions.begin() as db:
        result = db.execute(
            update(runs)
            .where(
                runs.c.owner == account["owner"],
                runs.c.id == key,
                runs.c.state == "queued",
                ~runs.c.dispatched,
            )
            .values(lease=lease, lease_until=stamp + 60_000, state="running", attempts=1, updated=stamp)
        )
        if result.rowcount != 1:
            raise RuntimeError("Expected one new demo turn")
    # Playwright already owns an asyncio loop. Run the actual worker on its own thread.
    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(lambda: asyncio.run(agent_worker.execute(key, lease))).result()
    with sessions() as db:
        state = db.scalar(select(runs.c.state).where(runs.c.owner == account["owner"], runs.c.id == key))
        if state != "completed":
            raise RuntimeError("Worker status: " + state)


def turn(client, account, text=NATURAL, *, cid=None, source=None):
    if cid is None:
        cid = str(uuid4())
        client.post("agent/conversations", json={"id": cid, "title": "新课 · 读图与匹配"}).raise_for_status()
        client.post("agent/current", json={"id": cid}).raise_for_status()
    source = source or dict(course_id=account["current"], asset_id=account["files"]["target"], page=1)
    key = str(uuid4())
    client.post(
        "agent/conversations/" + cid + "/turns", json=dict(id=key, text=text, source=source)
    ).raise_for_status()
    execute(account, key)
    view = client.get("agent/conversations/" + cid).raise_for_status().json()
    msg = view["messages"][-1]
    assert msg["role"] == "assistant" and msg["run_id"] == key
    return cid, msg
