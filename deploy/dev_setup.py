"""Run inside the development containers. Configuration is received on stdin."""

import asyncio
import base64
import io
import json
import os
import sys
import time
import wave

import httpx

DEEPSEEK = "https://api.deepseek.com"


def account(data):
    from sqlalchemy import select

    from learning.auth import digest, hasher
    from learning.db import Binding, User, sessions

    name, password, expected, ticket = (data.get(k) for k in ("name", "password", "owner", "ticket"))
    if ticket and len(ticket) < 32:
        raise SystemExit("Use a random TOOL_TICKET of at least 32 characters.")
    with sessions.begin() as db:
        user = db.get(User, expected) if expected else None
        if expected and (not user or (name and user.name != name)):
            raise SystemExit("The saved account does not match this database. Check LEARNING_SUBJECT.")
        if not user:
            user = db.scalar(select(User).where(User.name == name))
        if not user and password:
            if not name or len(password) < 10:
                raise SystemExit("An account name and password of at least 10 characters are required.")
            user = User(name=name, password_hash=hasher.hash(password))
            db.add(user)
            db.flush()
        if user and ticket:
            db.merge(
                Binding(
                    owner=user.id,
                    qwenpaw="http://qwenpaw:8088",
                    deeptutor="http://deeptutor:8001",
                    tool_digest=digest(ticket),
                )
            )
        print(json.dumps({"id": user.id, "name": user.name} if user else None))


def wait(client, path):
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        try:
            if client.get(path, timeout=4).is_success:
                return
        except httpx.RequestError:
            pass
        time.sleep(2)
    raise SystemExit(f"Service readiness timed out: {client.base_url}{path.lstrip('/')}")


def checked(response):
    if not response.is_success:
        raise SystemExit(f"{response.request.url.path}: HTTP {response.status_code}")
    return response.json()


def qwenpaw(data):
    with httpx.Client(base_url="http://127.0.0.1:8088", timeout=90, trust_env=False) as client:
        wait(client, "/api/healthz")
        result = checked(client.get("/api/plugins"))
        plugins = result if isinstance(result, list) else result.get("plugins", [])
        if not any(p.get("id") == "foundation-probe" and p.get("status") == "active" for p in plugins):
            installed = checked(client.post(
                "/api/plugins/install", json={"source": "/opt/foundation-probe", "force": True}
            ))
            if installed["status"] != "active":
                raise SystemExit("QwenPaw plugin did not become active.")
        checked(client.put("/api/models/deepseek/config", json={
            "enabled": True, "api_key": data["key"], "base_url": DEEPSEEK, "auto_discover": False,
        }))
        checked(client.put("/api/models/active", json={
            "provider_id": "deepseek", "model": data["model"], "model_type": "chat", "scope": "global",
        }))
    print("QwenPaw plugin and model configured.")


def deeptutor(data):
    model = data["model"]
    with httpx.Client(base_url="http://127.0.0.1:8001", timeout=30, trust_env=False) as client:
        wait(client, "/health/ready")
        result = checked(client.post("/api/settings/apply/provider", json={
            "service": "llm", "activate": True, "active_model_id": model,
            "profile": {
                "id": "learning-agent-deepseek", "name": "Learning Agent DeepSeek",
                "binding": "deepseek", "base_url": DEEPSEEK, "api_key": data["key"],
                "models": [{"id": model, "name": model, "model": model}],
            },
        }))
        llm = result["catalog"]["services"]["llm"]
        if llm["active_profile_id"] != "learning-agent-deepseek" or llm["active_model_id"] != model:
            raise SystemExit("DeepTutor did not activate the model.")
    print("DeepTutor model configured.")


def health(_data):
    with httpx.Client(base_url="http://web:8080", trust_env=False, timeout=4) as client:
        wait(client, "/")
        if client.get("/api/me").status_code != 401:
            raise SystemExit("Web gateway could not reach the authenticated backend API.")
    print("Web and backend are ready.")


def providers(data):
    from learning.speech import recognize

    results = []
    try:
        with httpx.Client(timeout=20) as client:
            response = client.post(f"{DEEPSEEK}/chat/completions", headers={
                "Authorization": "Bearer " + os.environ["CLASS_MODEL_KEY"],
            }, json={
                "model": os.environ["CLASS_MODEL_NAME"], "thinking": {"type": "disabled"},
                "max_tokens": 16, "messages": [{"role": "user", "content": "Reply with OK."}],
            })
        choices = response.json().get("choices", []) if response.is_success else []
        ok = bool(choices and choices[0]["message"]["content"])
        print(f"DeepSeek: HTTP {response.status_code}, replied: {ok}")
        results.append(ok)
    except Exception as exc:
        print(f"DeepSeek: {type(exc).__name__}")
        results.append(False)
    try:
        with wave.open(io.BytesIO(base64.b64decode(data["wav"]))) as audio:
            if (audio.getframerate(), audio.getnchannels(), audio.getsampwidth()) != (16000, 1, 2):
                raise ValueError("Expected 16 kHz mono 16-bit PCM")
            pcm = audio.readframes(audio.getnframes())
        segments = asyncio.run(asyncio.wait_for(recognize(pcm), timeout=40))
        print(f"Volcengine: segments received: {len(segments)}")
        results.append(bool(segments))
    except Exception as exc:
        response = getattr(exc, "response", None)
        print(f"Volcengine: HTTP {response.status_code}" if response is not None
              else f"Volcengine: {type(exc).__name__}")
        results.append(False)
    if not all(results):
        raise SystemExit("Provider checks failed. Check the keys, resource ID, and Docker network.")


def verify(data):
    scope = {"__name__": "learning_deployment_verification"}
    exec(compile(data["source"], "verify_deployment.py", "exec"), scope)
    scope["verify"]("http://web:8080", data["name"], data["password"])
    print("Login, DeepTutor notebook, QwenPaw task, stream, and tool callbacks passed.")


if __name__ == "__main__":
    action, data = json.load(sys.stdin)
    commands = {
        "account": account,
        "deeptutor": deeptutor,
        "health": health,
        "providers": providers,
        "qwenpaw": qwenpaw,
        "verify": verify,
    }
    commands[action](data)
