"""Use the ordinary student API and retain each native run for independent review."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import time
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid5

import httpx


def save(path, data):
    partial = path.with_suffix(".tmp")
    partial.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
    partial.replace(path)


def output_directory(run_id):
    if not run_id.startswith("SJ-") or Path(run_id).name != run_id:
        raise ValueError("Supply a new SJ- run name")
    path = Path(".local/student-journeys") / run_id
    path.mkdir(parents=True, exist_ok=True)
    return path


@contextmanager
def session(account_index=0):
    cfg = json.loads(Path(os.environ["ALAN_PARITY_CREDENTIALS"]).read_text(encoding="utf8"))
    if urlsplit(cfg["origin"]).hostname not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("Use the isolated loopback QA service")
    with httpx.Client(base_url=cfg["origin"], headers={"X-Learning-Client": "1"},
                      trust_env=False, timeout=100) as client:
        result = client.post("/api/login", params={"mobile": True}, json=cfg["accounts"][account_index])
        result.raise_for_status()
        client.headers["Authorization"] = "Bearer " + result.json()["token"]
        try:
            yield client
        finally:
            client.post("/api/logout")


def api(client, method, path, **kwargs):
    response = client.request(method, "/api/" + path, **kwargs)
    response.raise_for_status()
    return response.json()


def conversation(client, directory, name):
    key = str(uuid5(NAMESPACE_URL, directory.name + "/" + name))
    api(client, "POST", "agent/conversations", json={"id": key, "title": directory.name + " · " + name})
    return key


def turn(client, directory, cid, label, text, **options):
    key = str(uuid5(NAMESPACE_URL, cid + "/" + label))
    body = {"engine": "deeptutor", "capability": "chat", **options, "id": key, "text": text}
    save(directory / (label + "-request.json"), body)
    run = api(client, "POST", "agent/conversations/" + cid + "/turns", json=body)
    deadline = time.monotonic() + 360
    while run["state"] in ("queued", "running", "recovering") and time.monotonic() < deadline:
        time.sleep(0.8)
        run = api(client, "GET", "agent/runs/" + key)
    save(directory / (label + "-run.json"), run)
    if run["state"] != "completed":
        raise RuntimeError(f"{label}: {run['state']}")
    return run["answer"]
