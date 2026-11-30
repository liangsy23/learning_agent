from datetime import UTC, datetime, timedelta
from uuid import uuid4

from learning.assistant_api import visible_messages
from learning.auth import digest
from learning.db import Binding, User, sessions
from sqlalchemy import select


def test_chat_context_ticket_isolation(accounts, client):
    users, password = accounts
    tickets = [uuid4().hex for _ in users]
    with sessions.begin() as db:
        for name, ticket in zip(users, tickets, strict=True):
            owner = db.scalar(select(User.id).where(User.name == name))
            db.add(
                Binding(
                    owner=owner,
                    qwenpaw="http://qp-" + ticket,
                    deeptutor="http://dt-" + ticket,
                    tool_digest=digest(ticket),
                )
            )
    start = datetime.now(UTC) - timedelta(days=1)
    client.post(
        "/api/login", json={"name": users[0], "password": password}
    ).raise_for_status()
    client.post(
        "/api/classroom/schedule",
        json={
            "starts": start.isoformat(),
            "ends": (start + timedelta(hours=1)).isoformat(),
            "course": "物理",
            "term": "秋",
        },
    ).raise_for_status()
    lesson = client.get("/api/classroom/lessons").json()[0]["id"]
    path = "/internal/runtime/lessons"
    assert client.get(path).status_code == 401
    for i, ticket in enumerate(tickets):
        headers = {"Authorization": "Bearer " + ticket}
        result = client.get(path, headers=headers).json()
        assert [v["lesson_id"] for v in result["lessons"]] == (
            [lesson] if i == 0 else []
        )
        detail = client.get(
            "/internal/runtime/lesson", params={"lesson_id": lesson}, headers=headers
        )
        assert detail.status_code == (200 if i == 0 else 404)
        assert client.get("/api/assistant/history", headers=headers).status_code == 401
    assert (
        client.get(path, headers={"Authorization": "Bearer invalid"}).status_code == 403
    )
    assert (
        client.post(
            "/api/assistant/chat", json={"text": "hello", "user_id": users[1]}
        ).status_code
        == 422
    )
    assert client.post("/api/assistant/chat", json={"text": "   "}).status_code == 422


def test_unbound_chat_and_unverified_citation(accounts, client):
    name = accounts[0][0]
    client.post(
        "/api/login", json={"name": name, "password": accounts[1]}
    ).raise_for_status()
    for path in ("history", "preference"):
        assert client.get("/api/assistant/" + path).status_code == 503
    assert (
        client.post("/api/assistant/chat", json={"text": "最近一次课？"}).status_code
        == 503
    )
    row = visible_messages(
        [
            {
                "role": "assistant",
                "type": "message",
                "content": [{"type": "text", "text": f"证据[来源:{uuid4()}:1]"}],
            }
        ]
    )[0]
    assert row == {"role": "assistant", "text": "证据【出处待核实】", "sources": []}
