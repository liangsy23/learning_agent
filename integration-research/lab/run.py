"""Run one topology with real loopback services and an offline scripted provider."""

import argparse
from materials import upload_and_locate
from probes import native_timer, transport
from contextlib import ExitStack
import json
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer

import httpx
from common import ROOT, context, fixture

UP = Path(os.environ.get("LAB_UPSTREAM", "/workspace/integration-upstream"))
DT = os.environ.get("LAB_DT_PYTHON", "/tmp/int-dt/bin/python")
QP = os.environ.get("LAB_QP_PYTHON", "/tmp/int-qp/bin/python")
sys.path.insert(0, str(UP / "QwenPaw/tests/integration"))
from helpers import MockLLMHandler, register_mock_provider

http = httpx.Client(trust_env=False, timeout=45)


class Provider(MockLLMHandler):
    def log_message(self, *args):
        pass

    def _stream_completion(self):
        body = self._read_body()
        if any(
            "DELAY_CANCEL" in str(m.get("content"))
            for m in body["messages"]
            if m["role"] == "user"
        ):
            self.server.delay.set()
            time.sleep(3)
        outputs = [m["content"] for m in body["messages"] if m["role"] == "tool"]
        if not outputs:
            names = [t["function"]["name"] for t in body.get("tools", [])]
            if not names:
                return self._stream_text("provider probe")
            if "learning_context" not in names:
                print("missing learning_context in tools:", names, flush=True)
                return self._stream_text("missing tool")
            return self._stream_tool_call()
        raw = outputs[-1]
        if isinstance(raw, list):
            raw = " ".join(x.get("text", "") for x in raw)
        try:
            start = raw.index('{"student"')
            evidence, _ = json.JSONDecoder().raw_decode(raw[start:])
        except (ValueError, AttributeError):
            print("unreadable tool result", str(raw)[:500], flush=True)
            return self._stream_text("tool result unavailable")
        self.server.observed.append(evidence)
        return self._stream_text(evidence["advice"])


def free_url():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{sock.getsockname()[1]}"


def start(stack, name, cmd, work, env, url, health):
    output = stack.enter_context((work / (name + ".log")).open("a"))
    child = subprocess.Popen(
        cmd, cwd=work, stdout=output, stderr=subprocess.STDOUT, env=env
    )

    def stop():
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(10)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()

    stack.callback(stop)
    for _ in range(400):
        if child.poll() is not None:
            break
        try:
            if http.get(url + health).status_code == 200:
                return stop
        except httpx.ConnectError:
            pass
        time.sleep(0.2)
    raise RuntimeError(f"{name} failed readiness, see {output.name}")


class Api:
    def __init__(self, url):
        self.url = url

    def api_request(self, method, path, **kwargs):
        response = http.request(method, self.url + path, **kwargs)
        response.raise_for_status()
        return response


def prepare(stack, work, route, subject, ticket, backend, ingest_key):
    base = work / subject
    base.mkdir()
    dt, qp = free_url(), free_url()
    ctx = (backend + "/context/" + subject) if route == "C" else dt + "/lab/context"
    env = dict(
        os.environ,
        LAB_SUBJECT=subject,
        LAB_TICKET=ticket,
        LAB_QP_URL=qp,
        LAB_CONTEXT_URL=ctx,
        LAB_DT_URL=dt,
        QWENPAW_WORKING_DIR=str(base / "work"),
        QWENPAW_SECRET_DIR=str(base / "sec"),
        QWENPAW_BACKUP_DIR=str(base / "back"),
        QWENPAW_DEPENDENCY_STATE_DIR=str(work / "deps"),
        QWENPAW_RUNNING_IN_CONTAINER="true",
        XDG_CACHE_HOME=str(base / "cache"),
        DEEPTUTOR_HOME=str(base / "dt-home"),
        NO_PROXY="localhost,127.0.0.1",
    )
    (base / "dt-home").mkdir()
    launch = lambda url: ["--host", "127.0.0.1", "--port", url.rsplit(":", 1)[1]]
    dt_env = dict(
        env, PYTHONPATH=os.pathsep.join([str(ROOT / "lab"), str(UP / "DeepTutor")])
    )
    start(
        stack,
        "dt",
        [DT, "-m", "uvicorn", "dt_bridge:app", *launch(dt)],
        base,
        dt_env,
        dt,
        "/health/ready",
    )
    qp_cmd = [QP, "-m", "qwenpaw", "app", *launch(qp)]

    def launch_qp():
        log = base / "qp.log"
        previous = log.stat().st_size if log.exists() else 0
        stop_child = start(stack, "qp", qp_cmd, base, env, qp, "/api/healthz")
        if previous:
            for _ in range(120):
                with log.open("rb") as output:
                    output.seek(previous)
                    if (
                        b"Injected 'learning_context' into workspace 'default' ToolRegistry"
                        in output.read()
                    ):
                        break
                time.sleep(0.15)
            else:
                raise RuntimeError("Learning tool did not register after restart")
        return stop_child

    stop = launch_qp()
    api = Api(qp)
    api.api_request(
        "POST", "/api/plugins/install", json={"source": str(ROOT / "lab/learning-tool")}
    )
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    srv.tool_call_name = "learning_context"
    srv.observed = []
    srv.delay = threading.Event()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    stack.callback(srv.server_close)
    stack.callback(srv.shutdown)
    register_mock_provider(api, f"http://127.0.0.1:{srv.server_port}/v1")
    hdr = {"Authorization": "Bearer " + ticket}
    data = context(subject)
    refs = upload_and_locate(http, dt)
    data["lesson"]["material_refs"] = refs
    if route == "C":
        for _ in range(2):
            response = http.post(
                ctx, json=data, headers={"Authorization": "Bearer " + ingest_key}
            )
            response.raise_for_status()
        projection = http.get(dt + "/lab/projection", headers=hdr)
        projection.raise_for_status()
        assert projection.json()["chapter"] == data["lesson"]["chapter"]
        # A DeepTutor learning asset holds a reference. Its owner reads current progress from the backend.
        asset = {
            "lesson_ref": data["lesson"]["id"],
            "slides": data["course"]["materials"]["slides"],
        }
    else:
        asset = data
    notebook = (
        Api(dt)
        .api_request("POST", "/api/notebooks", json={"name": "it101-L08"})
        .json()["notebook"]
    )
    Api(dt).api_request(
        "POST",
        "/api/notebooks/actions/add-record",
        json={
            "notebook_ids": [notebook["id"]],
            "record_type": "reading",
            "title": "L08",
            "summary": "课堂处理完成",
            "user_query": "课堂归档",
            "output": json.dumps(asset, ensure_ascii=False),
        },
    )
    saved = Api(dt).api_request("GET", "/api/notebooks/" + notebook["id"]).json()
    assert json.loads(saved["records"][0]["output"]) == asset
    return dict(
        refs=refs,
        journal=str(work / "dispatch.db"),
        dt=dt,
        qp=qp,
        ctx=ctx,
        hdr=hdr,
        obs=srv.observed,
        delay=srv.delay,
        stop=stop,
        restart=launch_qp,
    )


def turn(route, user, conn):
    sid = f"console:{user}-L08-{route}"
    body = {
        "user_id": user,
        "session_id": sid,
        "channel": "console",
        "input": [
            {
                "role": "user",
                "type": "message",
                "content": [
                    {
                        "type": "text",
                        "text": "课前检查，查询我的课堂和学习证据，决定是否提醒。",
                    }
                ],
            }
        ],
    }
    submit = (
        conn["dt"] + "/lab/preview"
        if route == "A"
        else conn["qp"] + "/api/console/chat/task"
    )
    prefix = (
        conn["dt"] + "/lab/task/"
        if route == "A"
        else conn["qp"] + "/api/console/chat/task/"
    )
    args = [
        sys.executable,
        str(ROOT / "lab/worker.py"),
        "--submit",
        submit,
        "--poll",
        prefix,
        "--key",
        f"{user}:it101:L08:preclass",
        "--journal",
        conn["journal"],
    ]
    env = dict(
        os.environ,
        LAB_TICKET=conn["hdr"]["Authorization"].split(" ", 1)[1],
        LAB_TASK_BODY=json.dumps(body),
    )
    interrupted = subprocess.run(
        args + ["--interrupt-after-receipt"], env=env, timeout=45
    )
    assert interrupted.returncode == 75, interrupted.returncode
    recovered = subprocess.run(
        args, env=env, capture_output=True, text=True, timeout=100, check=True
    )
    receipt = json.loads(recovered.stdout)
    task_id, result = receipt["task"], receipt["result"]
    assert result.get("status") == "completed", str(result)[:500]
    assert conn["obs"], "Agent did not return a successful learning tool result"
    data = conn["obs"][-1]
    assert data["student"] == user and data["record"] == context(user)["record"]
    assert data["advice"] in json.dumps(result, ensure_ascii=False), str(result)[:600]
    assert data["lesson"]["material_refs"] == conn["refs"]
    assert len(conn["obs"]) == 1, "one scheduled turn must produce one context read"
    return {
        "worker_restarted_after_receipt": True,
        "task": task_id,
        "student": user,
        "session": sid,
        "notify": data["notify"],
        "advice": data["advice"],
    }


def run(route):
    work = Path(tempfile.mkdtemp(prefix="learning-" + route + "-"))
    print("private diagnostics:", work, flush=True)
    started = time.monotonic()
    tickets = {s["id"]: secrets.token_urlsafe() for s in fixture("students")}
    ingest_key = secrets.token_urlsafe()
    with ExitStack() as stack:
        backend = free_url()
        if route == "C":
            env = dict(
                os.environ,
                PYTHONPATH=str(ROOT / "lab"),
                LAB_CONTEXT_DB=str(work / "learning.db"),
                LAB_TICKETS=json.dumps(tickets),
                LAB_INGEST=ingest_key,
            )
            start(
                stack,
                "backend",
                [
                    DT,
                    "-m",
                    "uvicorn",
                    "backend:app",
                    "--port",
                    backend.rsplit(":", 1)[1],
                ],
                work,
                env,
                backend,
                "/docs",
            )
        # Each principal has separate runtime homes, ports and scoped service tickets.
        services = {
            u: prepare(stack, work, route, u, tickets[u], backend, ingest_key)
            for u in tickets
        }
        setup = time.monotonic() - started
        rejected = [
            http.get(services[v]["ctx"], headers=services[u]["hdr"]).status_code
            for u, v in [("A", "B"), ("B", "A")]
        ]
        assert rejected == [403, 403]
        ledger = work / "tasks.db"
        with sqlite3.connect(ledger) as db:
            db.execute(
                "create table jobs(student primary key,due real,status text,attempt integer,result text)"
            )
            db.execute("create table inbox(student primary key, message text not null)")
            db.executemany(
                "insert into jobs values(?,?,'pending',0,null)",
                [(u, time.time() + 1) for u in tickets],
            )

        def tick():
            with sqlite3.connect(ledger) as db:
                for (user,) in db.execute(
                    "select student from jobs where due<=? and status='pending'",
                    (time.time(),),
                ).fetchall():
                    if not db.execute(
                        "update jobs set status='running',attempt=attempt+1 where student=? and status='pending'",
                        (user,),
                    ).rowcount:
                        continue
                    db.commit()
                    try:
                        result = turn(route, user, services[user])
                    except Exception as exc:
                        db.execute(
                            "update jobs set status='failed',result=? where student=?",
                            (str(exc), user),
                        )
                        db.commit()
                        raise
                    if result["notify"]:
                        db.execute(
                            "insert into inbox values(?,?)",
                            (user, json.dumps(result, ensure_ascii=False)),
                        )
                    db.execute(
                        "update jobs set status='done',result=? where student=?",
                        (json.dumps(result, ensure_ascii=False), user),
                    )
                    db.commit()

        job, history = native_timer(Api(services["A"]["qp"]))
        tick()
        before = time.monotonic()
        services["A"]["stop"]()
        services["A"]["restart"]()
        post = (
            Api(services["A"]["qp"])
            .api_request("GET", f"/api/cron/jobs/{job}/history")
            .json()
        )
        assert history in post
        assert all(r["trigger"] == "scheduled" for r in post)
        restarted = time.monotonic()
        probe = transport(http, route, services["A"])
        tick()
        with sqlite3.connect(ledger) as db:
            inbox = [
                json.loads(x[0])
                for x in db.execute("select message from inbox order by student")
            ]
            rows = db.execute(
                "select student,status,attempt,result from jobs order by student"
            ).fetchall()
        assert [(r[1], r[2]) for r in rows] == [("done", 1), ("done", 1)]
        results = [json.loads(r[3]) for r in rows]
        old_task_poll = http.get(
            services["A"]["qp"] + "/api/console/chat/task/" + results[0]["task"]
        ).status_code
        history_isolation = {}
        for user in services:
            api = Api(services[user]["qp"])
            chats = api.api_request("GET", "/api/chats").json()
            sid = next(item["session"] for item in results if item["student"] == user)
            own = next(item for item in chats if item["session_id"] == sid)
            other = "B" if user == "A" else "A"
            assert all(item.get("user_id") != other for item in chats)
            saved = api.api_request("GET", "/api/chats/" + own["id"]).text
            assert context(other)["record"]["evidence"][0] not in saved
            assert "00:12:40" in saved or "本次无需" in saved
            history_isolation[user] = True
        assert [r["student"] for r in inbox] == ["A"] and "00:12:40" in inbox[0][
            "advice"
        ]
        report = dict(
            route=route,
            results=results,
            mock_inbox=inbox,
            cross_subject_http=rejected,
            material_refs=services["A"]["refs"],
            history_isolation=history_isolation,
            old_task_poll_after_restart=old_task_poll,
            timer_id=job,
            timer_history=post,
            native_once_unique=len(post) == 1,
            transport=probe,
            attempts=[r[2] for r in rows],
            setup_seconds=round(setup, 2),
            processing_seconds=round(before - started - setup, 2),
            restart_seconds=round(restarted - before, 2),
        )
        (ROOT / "test-results" / (route + ".json")).write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        )
        print(json.dumps(report, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("route", choices=list("ABC"))
    run(parser.parse_args().route)
