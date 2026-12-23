"""A press is durable before generation, and never borrowed across students."""
from hashlib import sha256
from uuid import uuid4

import pytest

from productivity_fixture import build_course, seed_student


@pytest.fixture
def lesson(client, accounts):
    names, password = accounts
    return seed_student(client, names[0], password, "empty", build_course())


def position(lesson, **fields):
    asset = lesson["files"]["slides"]
    return {**dict(mark_id=str(uuid4()), material_id=asset, file_revision=asset, page=13), **fields}


def base(lesson):
    return "/api/classroom/lessons/" + lesson["lesson"]


def test_recording_mark_retry_same_offset_different_pages_and_correction(lesson, client, accounts):
    rec = str(uuid4())
    path = "/api/classroom/recordings/" + rec
    data = b"synthetic " * 120
    a, b = [position(lesson, recording_id=rec, offset_ms=59500, page=i) for i in [13, 14]]
    meta = dict(lesson_id=lesson["lesson"], size=len(data), sha256=sha256(data).hexdigest(),
                marks=[a, b], marks_ms=[59500, 59500, 60000])
    for _ in range(2):
        client.put(path, json=meta).raise_for_status()
    rows = client.get(base(lesson) + "/marks").raise_for_status().json()
    assert {r["mark_id"] for r in rows} == {a["mark_id"], b["mark_id"]}
    assert all(r["audio"] is None and r["offset_ms"] == 59500 for r in rows)
    saved = next(r for r in client.get("/api/classroom/recordings").json() if r["id"] == rec)
    assert saved["pending_marks_ms"] == [59500, 60000]
    assert client.put(path, json={**meta, "marks": [dict(a, page=99)]}).status_code == 409
    mark_url = "/api/classroom/marks/" + a["mark_id"]
    correction = dict(revision=1, page=12, material_id=a["material_id"], file_revision=a["file_revision"])
    result = client.patch(mark_url, json=correction).raise_for_status().json()
    assert result["revision"] == 2 and result["page"] == 12
    assert client.patch(mark_url, json=dict(correction, page=13)).status_code == 409
    client.put(path, json=meta).raise_for_status()
    saved = {r["mark_id"]: r for r in client.get(base(lesson) + "/marks").json()}
    assert saved[a["mark_id"]]["page"] == 12 and saved[b["mark_id"]]["page"] == 14
    client.post("/api/login", json=dict(name=accounts[0][1], password=accounts[1])).raise_for_status()
    assert client.get(base(lesson) + "/marks").status_code == 404
    assert client.patch(mark_url, json=correction).status_code == 404


def test_page_only_replay_and_unknown_positions(lesson, client):
    url = base(lesson) + "/marks"
    here = position(lesson)
    for _ in range(2):
        item = client.put(url, json=here).raise_for_status().json()
        assert item["audio"] is None and item["recording_id"] is None and item["page"] == 13
    assert len(client.get(url).json()) == 1
    assert client.put(url, json=position(lesson, file_revision=str(uuid4()))).status_code == 409
    assert client.put(url, json=position(lesson, recording_id=lesson["recording"])).status_code == 422
    assert client.put(url, json=position(lesson, page=444)).status_code == 422
    other = lesson["files"]["other"]
    assert client.put(url, json=position(lesson, material_id=other, file_revision=other)).status_code == 404
    for ms, index in [(0, 0), (59500, 59), (62000, 61), (80000, None)]:
        row = client.put(url, json=position(lesson, recording_id=lesson["recording"], offset_ms=ms)).json()
        if index is None:
            assert row["audio"] is None
        else:
            assert row["audio"]["segment"] == index
            assert row["audio"]["start_ms"] <= ms <= row["audio"]["end_ms"] + 100
            assert any(r["segment"] == index for r in row["audio"]["context"])
    client.delete(base(lesson)).raise_for_status()
    assert client.get(url).status_code == 409


def test_same_sentence_keeps_two_independent_links_and_revocation(lesson, client):
    from sqlalchemy import update
    from learning.classroom_schema import recordings
    from learning.db import sessions
    from learning.workspace import Source, resolve
    from fastapi import HTTPException
    ids = lesson["files"]
    items = [dict(topic="读图", segment=59, quote="读出归一化阻抗",
                  chapter=f"课件 · {page}", material_id=ids[role], file_revision=ids[role])
             for role, page in (("slides", 13), ("supplement", 155))]
    with sessions.begin() as db:
        db.execute(update(recordings).where(recordings.c.id == lesson["recording"]).values(evidence=items))
    views = client.get("/api/classroom/recordings").json()[0]["evidence"]
    assert len({r["link_id"] for r in views}) == 2
    with sessions() as db:
        for row in views:
            src = Source(recording_id=lesson["recording"], segment=59, link_id=row["link_id"])
            ref = resolve(db, lesson["owner"], src)
            assert (ref["asset_id"], ref["page"]) == (row["material_id"], row["page"])
        assert "asset_id" not in resolve(db, lesson["owner"], Source(
            recording_id=lesson["recording"], segment=59))
    client.patch("/api/files/" + ids["supplement"] + "/assignment",
                 json=dict(course_id=lesson["other"])).raise_for_status()
    views = client.get("/api/classroom/recordings").json()[0]["evidence"]
    assert not any(e.get("material_id") == ids["supplement"] for e in views)
    with sessions() as db, pytest.raises(HTTPException) as exc:
        resolve(db, lesson["owner"], src)
    assert exc.value.status_code == 404
