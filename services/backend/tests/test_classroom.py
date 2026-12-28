from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import uuid4


def test_classroom_capture(accounts, client, monkeypatch):
    from learning import class_worker

    users, password = accounts

    def login(i):
        client.post(
            "/api/login", json={"name": users[i], "password": password}
        ).raise_for_status()

    base = "/api/classroom"
    login(0)
    material = client.post("/api/files?name=chapter.txt", content=b"gravity").json()[
        "id"
    ]
    start = datetime.now(UTC) + timedelta(hours=1)
    slot = {
        "term": "秋季",
        "course": "物理",
        "weeks": 2,
        "starts": start.isoformat(),
        "ends": (start + timedelta(hours=1)).isoformat(),
        "material_id": material,
        "chapter": "引力",
    }
    assert client.post(base + "/schedule", json=slot).status_code == 201
    first, second = client.get(base + "/lessons").json()
    assert second["starts"] - first["starts"] == 7 * 86400
    assert first["id"] != second["id"]
    slot.update(starts=(start + timedelta(minutes=1)).isoformat())
    client.put(base + "/lessons/" + first["id"], json=slot).raise_for_status()
    client.delete(base + "/lessons/" + second["id"]).raise_for_status()
    assert client.get(base + "/lessons").json()[1]["cancelled"]

    data = b"sample data" * 1700000
    path = base + "/recordings/" + str(uuid4())
    meta = {
        "lesson_id": first["id"],
        "size": len(data),
        "sha256": sha256(data).hexdigest(),
        "marks_ms": [500],
    }
    assert client.put(path, json=meta).json()["received"] == 0
    assert client.get(base + "/recordings").json()[0]["pending_marks_ms"] == [500]
    chunk = 1024 * 1024
    assert (
        client.put(path + "/chunk?offset=0", content=data[:chunk]).json()["received"]
        == chunk
    )
    assert client.put(path + "/chunk?offset=0", content=data[:chunk]).status_code == 409
    assert client.get(base + "/recordings").json()[0]["status"] == "uploading"
    assert client.get(path + "/audio").status_code == 409
    assert client.put(path, json=meta).json()["received"] == chunk
    login(1)
    assert client.get(base + "/lessons").json() == []
    assert client.post(base + "/schedule", json=slot).status_code == 404
    assert client.put(path, json=meta).status_code == 404
    assert client.put(path + "/chunk?offset=0", content=b"x").status_code == 404
    assert client.get(path + "/audio").status_code == 404
    login(0)
    for i in range(chunk, len(data), chunk):
        client.put(
            path + "/chunk", params={"offset": i}, content=data[i : i + chunk]
        ).raise_for_status()
    assert client.put(path, json=meta).json() == {"status": "queued", "received": len(data)}
    assert client.get(path + "/audio").content == data
    assert len(client.get(base + "/recordings").json()) == 1
    transcript = [{"start_ms": 100, "end_ms": 900, "text": "引力"}]

    async def transcribe(audio):
        assert audio.name == path.rsplit("/", 1)[-1]
        return transcript

    monkeypatch.setattr(class_worker, "transcribe", transcribe)
    monkeypatch.setattr(class_worker, "analyze", lambda segments, asset, chapter: [])
    assert not class_worker.work_once(str(uuid4()))
    assert class_worker.work_once(path.rsplit("/", 1)[-1])
    assert client.get(base + "/recordings").json()[0]["status"] == "transcribed"
    # Don't process another student's recording with this test's mocked model.
    assert class_worker.work_once(path.rsplit("/", 1)[-1])
    ready = client.get(base + "/recordings").json()[0]
    assert (ready["status"], ready["segments"], ready["evidence"]) == ("ready", transcript, [])
    assert client.post(path + "/process").json() == {"status": "ready"}
    assert ready.get("pending_marks_ms", []) == []
    assert ready["question_segments"] == [0]
    from learning.classroom_schema import personal_evidence
    from learning.db import sessions
    from sqlalchemy import select
    with sessions() as db:
        marks = db.execute(select(personal_evidence.c.kind, personal_evidence.c.segment).where(
            personal_evidence.c.recording_id == path.rsplit("/", 1)[-1]
        )).all()
    assert marks == [("student_question", 0)]


def test_checksum_recovery(accounts, client):
    names, password = accounts
    client.post(
        "/api/login", json={"name": names[0], "password": password}
    ).raise_for_status()
    base = "/api/classroom"
    client.post(
        base + "/schedule",
        json={
            "term": "春",
            "course": "化学",
            "starts": "2027-03-01T08:00:00+08:00",
            "ends": "2027-03-01T09:00:00+08:00",
        },
    ).raise_for_status()
    lesson = client.get(base + "/lessons").json()[0]["id"]
    data = b"a" * 100
    path = base + "/recordings/" + str(uuid4())
    meta = {"lesson_id": lesson, "size": len(data), "sha256": sha256(data).hexdigest()}
    client.put(path, json=meta).raise_for_status()
    assert client.put(path + "/chunk?offset=0", content=b"b" * 100).status_code == 422
    assert client.put(path, json=meta).json() == {"status": "uploading", "received": 0}
    assert (
        client.put(path + "/chunk?offset=0", content=data).json()["status"] == "queued"
    )


def test_personal_question_is_explicit_and_private(accounts, client):
    from learning.classroom_schema import recordings
    from learning.db import sessions

    users, password = accounts
    client.post(
        "/api/login", json={"name": users[0], "password": password}
    ).raise_for_status()
    base = "/api/classroom"
    client.post(
        base + "/schedule",
        json={
            "term": "秋",
            "course": "物理",
            "starts": "2027-11-01T08:00:00Z",
            "ends": "2027-11-01T09:00:00Z",
        },
    ).raise_for_status()
    lesson = client.get(base + "/lessons").json()[0]["id"]
    key = str(uuid4())
    meta = {"lesson_id": lesson, "size": 100, "sha256": sha256(b"x" * 100).hexdigest()}
    path = base + "/recordings/" + key
    client.put(path, json=meta).raise_for_status()
    client.put(path + "/chunk?offset=0", content=b"x" * 100).raise_for_status()
    with sessions.begin() as db:
        db.execute(
            recordings.update()
            .where(recordings.c.id == key)
            .values(segments=[{"start_ms": 100, "end_ms": 900, "text": "测试片段"}])
        )
    assert client.get(base + "/questions").json() == []
    assert client.put(path + "/questions/1").status_code == 422
    question = client.put(path + "/questions/0").json()
    assert client.put(path + "/questions/0").json() == question
    assert len(client.get(base + "/questions").json()) == 1
    client.post(
        "/api/login", json={"name": users[1], "password": password}
    ).raise_for_status()
    assert client.get(base + "/questions").json() == []
    assert client.put(path + "/questions/0").status_code == 404


def test_schedule_import_and_week_parity(accounts, client):
    users, password = accounts
    base = "/api/classroom"

    def for_user(i):
        client.post(
            "/api/login", json={"name": users[i], "password": password}
        ).raise_for_status()

    def lessons():
        return client.get(base + "/lessons").json()

    header = "学期,课程,上课时间,下课时间,起始教学周,覆盖周数,周次规则,教师,地点\n"
    line = '春季,物理,2027-03-08 08:00,2027-03-08 09:00,2,4,单周,李老师,"A楼,201"\n'

    def upload(*rows):
        return client.post(
            base + "/schedule/import",
            content=(header + "".join(rows)).encode("utf-8-sig"),
            headers={"Content-Type": "text/csv"},
        )

    for_user(0)
    assert upload(line).json() == {"created": 2}
    first, last = lessons()
    assert [first["teaching_week"], last["teaching_week"]] == [3, 5]
    assert datetime.fromtimestamp(first["starts"], UTC) == datetime(
        2027, 3, 15, tzinfo=UTC
    )
    assert last["starts"] - first["starts"] == 14 * 86400
    assert first["week_pattern"] == "odd" and first["teacher"] == "李老师"
    assert first["location"] == "A楼,201"

    assert upload(line).status_code == 409
    other = line.replace("物理", "化学")
    conflict = upload(other, line)
    assert conflict.status_code == 409 and "第 3 行" in conflict.json()["detail"]
    assert upload(other, line.replace("单周", "未知")).status_code == 422
    assert upload(other, line.replace("2,4,单周", "52,2,每周")).status_code == 422
    assert len(lessons()) == 2

    move = {"starts": "2027-03-16T00:00:00Z", "ends": "2027-03-16T01:00:00Z"}
    url = f"{base}/lessons/{first['id']}"
    client.put(url, json=move).raise_for_status()
    assert lessons()[0]["teacher"] == "李老师"
    client.put(url, json={**move, "location": "B楼", "teacher": ""}).raise_for_status()
    assert lessons()[0]["location"] == "B楼" and lessons()[0]["teacher"] == ""
    assert lessons()[1]["location"] == "A楼,201"

    for_user(1)
    assert lessons() == []
    assert client.put(url, json=move).status_code == 404
    manual = {
        **move,
        "term": "春季",
        "course": "物理",
        "first_week": 1,
        "weeks": 5,
        "week_pattern": "even",
        "location": "实验室",
    }
    assert client.post(base + "/schedule", json=manual).json() == {"created": 2}
    assert [r["teaching_week"] for r in lessons()] == [2, 4]
    assert all(r["location"] == "实验室" for r in lessons())
    assert (
        client.post(base + "/schedule", json={**manual, "weeks": 1}).status_code == 422
    )
