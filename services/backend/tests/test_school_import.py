from uuid import uuid4

import pytest
from fastapi import HTTPException
from learning.school_import import SchoolSnapshot, parse_snapshot


def snapshot(name="课程解析检查"):
    card = f'<div class="table-class"><h4>{name}</h4><ul><li>上课时间:第3-4,6周 2[01-02]节</li><li>上课地点:教学楼 A</li></ul></div>'
    return {"term":"2026-2027-1", "anchor_date":"2026-12-03", "anchor_week":14,
            "pages":[{"html":'<li class="row-one"><h5>1</h5>08:00~08:45</li><li class="row-one"><h5>2</h5>08:50~09:35</li>'+card+card}]}


def test_school_parser_uses_real_times_disjoint_weeks_and_deduplicates():
    rows = parse_snapshot(SchoolSnapshot.model_validate(snapshot()))
    assert len(rows) == 3
    assert [r.first_week for r in rows] == [3, 4, 6]
    assert rows[0].starts.isoformat() == "2026-09-15T08:00:00+08:00"
    assert rows[0].ends.isoformat() == "2026-09-15T09:35:00+08:00"
    bad = snapshot(); bad["pages"][0]["html"] = bad["pages"][0]["html"].replace("第3-4,6周", "时间待定")
    with pytest.raises(HTTPException):
        parse_snapshot(SchoolSnapshot.model_validate(bad))


def test_school_import_and_course_delete_are_idempotent_and_isolated(accounts, client):
    names, password = accounts
    client.post("/api/login", json={"name":names[0], "password":password}).raise_for_status()
    data = snapshot("导入检查 " + uuid4().hex[:6])
    preview = client.post("/api/classroom/school/preview", json=data)
    assert preview.status_code == 200 and preview.json()["count"] == 3
    assert client.post("/api/classroom/school/import", json=data).json() == {"created":3,"skipped":0}
    assert client.post("/api/classroom/school/import", json=data).json() == {"created":0,"skipped":3}
    rows = client.get("/api/classroom/lessons").json()
    course = rows[0]["course_id"]
    from learning.db import User, sessions
    from learning.workspace import Source, resolve
    from sqlalchemy import select
    with sessions() as db:
        owner = db.scalar(select(User.id).where(User.name == names[0]))
        other = db.scalar(select(User.id).where(User.name == names[1]))
        assert resolve(db, owner, Source(course_id=course))["course_id"] == course
        with pytest.raises(HTTPException):
            resolve(db, other, Source(course_id=course))
    # Deleting a recorded course must clear dependent evidence/reminders while keeping documents.
    from hashlib import sha256
    raw = b"class audio" * 20
    rec = "/api/classroom/recordings/" + str(uuid4())
    client.put(rec, json={"lesson_id": rows[0]["id"], "size":len(raw), "sha256":sha256(raw).hexdigest()}).raise_for_status()
    client.put(rec+"/chunk?offset=0", content=raw).raise_for_status()
    file = client.post("/api/files?name=keep.txt", content=b"keep this document").json()
    client.post("/api/login", json={"name":names[1], "password":password}).raise_for_status()
    assert client.delete("/api/classroom/courses/"+course).status_code == 404
    client.post("/api/login", json={"name":names[0], "password":password}).raise_for_status()
    response = client.delete("/api/classroom/courses/"+course)
    assert response.status_code == 200, response.text
    assert response.json()["lessons"] == 3
    assert client.get("/api/classroom/lessons").json() == []
    archived = client.get("/api/classroom/recordings").json()
    assert len(archived) == 1 and archived[0]["archived"] and archived[0]["lesson_id"] is None
    assert client.get(rec+"/audio").content == raw
    assert any(r["id"] == file["id"] for r in client.get("/api/files").json())
    assert client.delete("/api/classroom/courses/"+course).status_code == 404


def test_semester_grid_keeps_split_teachers_and_adjusted_weeks():
    data = snapshot()
    data["pages"] = [{"html": '''<table><tr><th>1<br>08:00-08:45</th><th>2<br>08:50-09:35</th></tr>
      <div class="kbcontent" id="grid-4-2">电磁场<br><font title="老师">教师甲</font><br>
      <font title="周次(节次)">3-4(周)[01-02节]</font><br><font title="教室">A</font><br>
      ---------------------<br>电磁场<span>P</span><br><font title="老师">教师乙</font><br>
      <font title="周次(节次)">6(周)[01-02节]</font><br><font title="教室">B</font></div></table>'''}]
    rows = parse_snapshot(SchoolSnapshot.model_validate(data))
    assert len(rows) == 3
    assert rows[-1].course == "电磁场"
    assert rows[-1].teacher == "教师乙" and rows[-1].location == "B"
    assert rows[-1].starts.weekday() == 3
