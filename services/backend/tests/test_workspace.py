import time
from uuid import uuid4

from learning.db import User, sessions
from learning.workspace_schema import activities
from sqlalchemy import select


def test_quiz_submission_is_private_and_replayable(client, accounts):
    names, pw = accounts
    key = str(uuid4())
    with sessions.begin() as db:
        owner = db.scalar(select(User.id).where(User.name == names[0]))
        db.execute(
            activities.insert().values(
                id=key,
                owner=owner,
                created=int(time.time() * 1000),
                kind="quiz",
                source={},
                product={
                    "question": "选一项",
                    "options": ["甲", "乙", "丙"],
                    "correct": 0,
                    "explanation": "解析",
                },
            )
        )
    path = "/api/workspace/activities"
    assert client.get(path).status_code == 401
    client.post(
        "/api/login", json={"name": names[1], "password": pw}
    ).raise_for_status()
    assert client.get(path).json() == []
    action = f"{path}/{key}/answer"
    assert client.post(action, json={"choice": 0}).status_code == 404
    client.post(
        "/api/login", json={"name": names[0], "password": pw}
    ).raise_for_status()
    [entry] = client.get(path).json()
    assert entry["answer"] is None and not {"explanation", "correct"}.intersection(
        entry["product"]
    )
    assert client.post(action, json={"choice": 4}).status_code == 422
    result = client.post(action, json={"choice": 1}).json()
    assert (
        result["answer"] == {"choice": 1, "correct": False}
        and result["product"]["correct"] == 0
    )
    assert client.post(action, json={"choice": 1}).json() == result
    assert client.post(action, json={"choice": 0}).status_code == 409


def test_source_must_be_owned_before_agent_or_reader_call(client, accounts):
    names, pw = accounts
    client.post(
        "/api/login", json={"name": names[0], "password": pw}
    ).raise_for_status()
    asset = client.post("/api/files?name=lecture.pdf", content=b"%PDF-fixture").json()[
        "id"
    ]
    client.post(
        "/api/login", json={"name": names[1], "password": pw}
    ).raise_for_status()
    assert client.get(f"/api/workspace/materials/{asset}/pdf").status_code == 404
    assert client.get(f"/api/workspace/materials/{asset}").status_code == 404
    kind = {"id": str(uuid4()), "kind": "graph"}
    assert (
        client.post(
            "/api/workspace/activities", json={**kind, "source": {"asset_id": asset}}
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/workspace/activities", json={**kind, "source": {}}
        ).status_code
        == 422
    )
    assert client.get("/api/workspace/notes").status_code == 503
    assert client.get("/internal/runtime/workspace/notes").status_code == 401
