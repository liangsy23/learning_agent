"""Acceptance tests against a live backend. Accounts are created in a disposable test DB."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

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
    image = client.post("/api/files?name=figure.png", content=b"\x89PNG\r\n\x1a\nfixture").json()
    preview = client.get("/api/files/" + image["id"] + "/image")
    assert preview.status_code == 200 and preview.headers["content-type"] == "image/png"
    client.post("/api/login", json={"name": names[1], "password": password}).raise_for_status()
    assert client.get("/api/files/" + image["id"] + "/image").status_code == 404
    client.post("/api/login", json={"name": names[0], "password": password}).raise_for_status()
    assert client.delete("/api/files/" + image["id"]).status_code == 204
    assert (
        client.post(
            "/api/files?name=large.bin", content=b"x" * (64 * 1024 * 1024 + 1)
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


def test_file_assignment_and_isolation(accounts, client):
    names, password = accounts
    client.post(
        "/api/login", json={"name": names[0], "password": password}
    ).raise_for_status()
    for term in ("春季", "秋季"):
        client.post(
            "/api/classroom/schedule",
            json={
                "term": term,
                "course": "数字信号处理",
                "starts": "2026-03-02T08:00:00+08:00",
                "ends": "2026-03-02T09:40:00+08:00",
                "weeks": 1,
            },
        ).raise_for_status()
    lessons = {row["term"]: row for row in client.get("/api/classroom/lessons").json()}
    spring, fall = lessons["春季"], lessons["秋季"]
    content = b"%PDF fake upload"
    handout = client.post(
        "/api/files",
        params={"name": "第一章讲义.pdf", "lesson_id": spring["id"]},
        content=content,
    ).json()
    exercise = client.post(
        "/api/files",
        params={"name": "第一章练习.pdf", "course_id": spring["course_id"]},
        content=content,
    ).json()
    unassigned = client.post(
        "/api/files", params={"name": "附录.pdf"}, content=content
    ).json()
    assert handout["course_id"] == spring["course_id"]
    assert handout["course"] == spring["course"] and handout["term"] == "春季"
    assert handout["lesson_id"] == spring["id"] and exercise["lesson_id"] is None
    assert exercise["course_id"] == spring["course_id"]
    assert unassigned["course_id"] is None and unassigned["course"] is None
    assert unassigned["term"] is None and unassigned["lesson_id"] is None

    assignment = f'/api/files/{unassigned["id"]}/assignment'
    mismatch = {"course_id": fall["course_id"], "lesson_id": spring["id"]}
    assert client.patch(assignment, json=mismatch).status_code == 422
    assert (
        client.post(
            "/api/files", params={"name": "错配.pdf", **mismatch}, content=content
        ).status_code
        == 422
    )
    moved = client.patch(assignment, json={"course_id": fall["course_id"]}).json()
    assert moved["course_id"] == fall["course_id"] and moved["term"] == "秋季"
    listed = {item["id"]: item for item in client.get("/api/files").json()}
    assert listed == {file["id"]: file for file in (handout, exercise, moved)}
    assert client.get(f'/api/files/{handout["id"]}').content == content
    assert client.patch(
        assignment, json={"course_id": None, "lesson_id": None}
    ).json()["course_id"] is None

    client.post(
        "/api/login", json={"name": names[1], "password": password}
    ).raise_for_status()
    assert client.get("/api/files").json() == []
    assert client.patch(assignment, json={"course_id": fall["course_id"]}).status_code == 404
    for params in ({"course_id": fall["course_id"]}, {"lesson_id": fall["id"]}):
        assert client.post(
            "/api/files", params={"name": "越权.pdf", **params}, content=content
        ).status_code == 404


def test_upload_retry_reuses_asset(accounts, client):
    names, password = accounts
    client.post(
        "/api/login", json={"name": names[0], "password": password}
    ).raise_for_status()
    upload_id = str(uuid4())
    params = {"name": "重复上传.pdf", "upload_id": upload_id}
    content = b"%PDF retry"
    first = client.post("/api/files", params=params, content=content)
    assert first.status_code == 201 and first.json()["id"] == upload_id
    second = client.post("/api/files", params=params, content=content)
    assert second.status_code == 201 and second.json() == first.json()
    assert client.get("/api/files").json() == [first.json()]
    assert client.get(f"/api/files/{upload_id}").content == content
    assert client.post(
        "/api/files", params={**params, "name": "其他文件.pdf"}, content=content
    ).status_code == 409
    assert (
        client.post("/api/files", params=params, content=content + b"x").status_code
        == 409
    )
    client.post(
        "/api/login", json={"name": names[1], "password": password}
    ).raise_for_status()
    assert client.post("/api/files", params=params, content=content).status_code == 409
    assert client.get("/api/files").json() == []
