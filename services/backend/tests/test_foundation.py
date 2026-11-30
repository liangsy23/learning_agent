"""Acceptance tests against a live backend. Accounts are created in a disposable test DB."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import update

from learning.auth import digest
from learning.db import Session, sessions


def test_remembered_mobile_session_survives_expiration_and_can_be_revoked(accounts, client):
    names, password = accounts
    body = {"name": names[0], "password": password, "remember_session": True}
    web = client.post("/api/login", json=body)
    persistent = client.post("/api/login?mobile=true", json=body).json()["token"]
    legacy = client.post(
        "/api/login?mobile=true", json={"name": names[0], "password": password}
    ).json()["token"]
    tokens = (web.cookies["learning_session"], persistent, legacy)
    with sessions.begin() as db:
        db.execute(
            update(Session)
            .where(Session.digest.in_([digest(token) for token in tokens]))
            .values(expires=datetime.now(timezone.utc) - timedelta(days=1))
        )
    assert client.get("/api/me").status_code == 401
    assert (
        client.get("/api/me", headers={"Cookie": "learning_session=" + persistent}).status_code
        == 401
    )
    assert (
        client.get("/api/me", headers={"Authorization": "Bearer " + legacy}).status_code
        == 401
    )
    headers = {"Authorization": "Bearer " + persistent}
    assert client.get("/api/me", headers=headers).json()["name"] == names[0]
    assert client.post("/api/logout", headers=headers).status_code == 204
    assert client.get("/api/me", headers=headers).status_code == 401


def test_user_and_files(accounts, client):
    names, password = accounts
    assert client.get("/api/me").status_code == 401
    assert (
        client.post(
            "/api/login", json={"name": names[0], "password": "bad"}
        ).status_code
        == 401
    )
    login = client.post("/api/login", json={"name": names[0], "password": password})
    assert login.status_code == 200 and "HttpOnly" in login.headers["set-cookie"]
    assert client.get("/api/me").json()["name"] == names[0]
    content = b"\x00phase1\xff"
    uploaded = client.post("/api/files", params={"name": "讲义.bin"}, content=content)
    assert uploaded.status_code == 201
    path = "/api/files/" + uploaded.json()["id"]
    assert client.get(path).content == content
    mobile = client.post(
        "/api/login?mobile=true", json={"name": names[0], "password": password}
    ).json()["token"]
    assert client.post("/api/logout").status_code == 204
    assert client.get(path).status_code == 401
    client.headers["Authorization"] = "Bearer " + mobile
    assert client.get(path).content == content
    assert client.get("/internal/runtime/probe").status_code == 403
    assert client.post("/api/logout").status_code == 204
    assert client.get(path).status_code == 401
    del client.headers["Authorization"]
    client.post(
        "/api/login", json={"name": names[1], "password": password}
    ).raise_for_status()
    assert client.get(path).status_code == 404 and client.get("/api/files").json() == []
    assert client.get("/api/integrations/workspace/notebooks").status_code == 503
    assert client.post("/api/integrations/agent/tasks").status_code == 503
    assert client.get("/internal/runtime/probe").status_code == 401


def test_invalid_upload_and_request(accounts, client):
    names, password = accounts
    client.post(
        "/api/login", json={"name": names[0], "password": password}
    ).raise_for_status()
    assert (
        client.post(
            "/api/files?name=large.bin", content=b"x" * (16 * 1024 * 1024 + 1)
        ).status_code
        == 413
    )
    assert (
        client.post("/api/files", params={"name": "a/b"}, content=b"no").status_code
        == 422
    )
    del client.headers["X-Learning-Client"]
    assert client.post("/api/files?name=example", content=b"x").status_code == 403
    assert client.get("/api/files").json() == []
