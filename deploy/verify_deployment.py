"""Exercise a provisioned account and its configured model via the deployed client API."""

import getpass
import json
import os
import time
from uuid import UUID

import httpx


def probe_receipt(messages, owner):
    for message in messages:
        if message.get("type") != "plugin_call_output":
            continue
        for part in message["content"]:
            result = part.get("data", {})
            if (
                result.get("name") == "foundation_probe"
                and result.get("state") == "success"
            ):
                callback = json.loads(result["output"])
                assert callback["subject"] == owner
                UUID(hex=callback["receipt"])
                return callback
    raise AssertionError("The runtime returned no successful foundation_probe result")


def verify(origin, name, password):
    with httpx.Client(
        base_url=origin, trust_env=False, timeout=90, headers={"X-Learning-Client": "1"}
    ) as client:

        def request(method, path, **kwargs):
            res = client.request(method, "/api/" + path, **kwargs)
            res.raise_for_status()
            return res.json()

        login = request(
            "POST", "login?mobile=true", json={"name": name, "password": password}
        )
        client.headers["Authorization"] = "Bearer " + login["token"]
        try:
            owner = request("GET", "me")["id"]
            books = "integrations/workspace/notebooks"
            book = request("POST", books)["id"]
            assert any(b["id"] == book for b in request("GET", books)["notebooks"])
            tasks = "integrations/agent/tasks"
            task = request("POST", tasks)["task_id"]
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline:
                job = request("GET", tasks + "/" + task)
                if job["status"] in {"failed", "finished"}:
                    break
                time.sleep(0.5)
            assert job.get("result", {}).get("status") == "completed", (
                f"Task {task} status: {job['status']}"
            )
            first = probe_receipt(job["result"]["output"], owner)
            with client.stream("POST", "/api/integrations/agent/stream") as stream:
                stream.raise_for_status()
                assert stream.headers["content-type"].startswith("text/event-stream")
                frames = [
                    line[5:].strip()
                    for line in stream.iter_lines()
                    if line.startswith("data:")
                ]
            events = [
                json.loads(frame) for frame in frames if frame and frame != "[DONE]"
            ]
            completed = next(
                e
                for e in reversed(events)
                if isinstance(e, dict)
                and e.get("status") == "completed"
                and "output" in e
            )
            second = probe_receipt(completed["output"], owner)
            assert len(frames) > 1 and first["receipt"] != second["receipt"]
            return {
                "task": task,
                "sse_frames": len(frames),
                "backend_callback_receipts": [first, second],
                "deeptutor_notebook": book,
            }
        finally:
            client.post("/api/logout").raise_for_status()


if __name__ == "__main__":
    report = verify(
        os.getenv("WEB_ORIGIN", "http://localhost:8080"),
        os.environ["ACCOUNT_NAME"],
        os.getenv("ACCOUNT_PASSWORD") or getpass.getpass("Account password: "),
    )
    print(json.dumps(report))
