from datetime import datetime, time
from types import SimpleNamespace

from sqlalchemy import select

from learning import classroom_changes as ch
from learning.db import User, sessions


def test_only_direct_timetable_requests():
    def asked(text):
        return ch.requested(SimpleNamespace(capability="chat", method=None, config={}, text=text,
                                            quoted_message_id=None, workspace_ref=None))

    assert asked("根据通知调整课程表并提前五分钟提醒我")
    assert asked("帮我改一下课表，上课前五分钟提醒我。")
    for text in ("怎么调整课表", "你能不能改课表", "先别帮我改课表", "请解释这份调课通知",
                 "调课通知", "我已经改完课表了", "如果按这个改课表呢", "翻译这个调课通知"):
        assert not asked(text)
    assert ch.reminder("课前五分钟提醒") == 5
    assert ch.reminder("提前半小时提醒我") == 30
    assert ch.reminder("提前提醒我") == -1
    assert ch.reminder("提前4小时提醒") == -1
    assert ch.reminder("改课表") is None
    assert ch.stated(time(4, 30), "2027-01-06 04:30 开始")
    assert not ch.stated(time(4, 30), "改到14:30")
    assert not ch.stated(time(4, 30), "下午 4:30")
    assert ch.stated(time(14, 30), "下午2点半")
    assert not ch.stated(time(14, 0), "下午2点半")


def test_change_only_one_lesson_and_revoke_exact_change(accounts, client, monkeypatch):
    users, pw = accounts
    def login(i):
        client.post("/api/login", json={"name": users[i], "password": pw}).raise_for_status()

    login(0)
    with sessions() as db:
        owner = db.scalar(select(User.id).where(User.name == users[0]))
    now = int(datetime.fromisoformat("2027-01-04T08:30:00+08:00").timestamp())
    monkeypatch.setattr(ch, "epoch", lambda: now)
    path = "/api/classroom/"
    def lessons():
        return client.get(path + "lessons").raise_for_status().json()

    def schedule(course, start, end, weeks):
        client.post(path + "schedule", json={"term": "秋季", "course": course, "weeks": weeks,
                    "starts": start + "+08:00", "ends": end + "+08:00", "location": "旧楼"}).raise_for_status()

    schedule("信息论与编码基础B", "2027-01-08T09:50", "2027-01-08T11:25", 2)
    orig, following = lessons()
    slot = orig["id"]
    request = "帮我改课表，上课前五分钟提醒我"
    reading = dict(single=True, course="信息论与编码基础", old_day="本周五", old_period="上午",
                   new_day="本周三", new_clock="14:30", end_clock="", room="未来学习大楼 309", unclear="",
                   notice="本周五上午的信息论与编码基础调整至本周三14:30，改到未来学习大楼309。")
    def adjust(snap=None, **overrides):
        with sessions.begin() as db:
            result = dict(reading=dict(reading, **overrides), lead=ch.reminder(request), pictured=True,
                          submitted=now, snapshot=snap if snap is not None else ch.snapshot(db, owner))
            return ch.apply(db, owner, request, result)

    for wrong in [dict(single=False), dict(room="310"), dict(new_clock="04:30"), dict(new_day="下周三")]:
        assert adjust(**wrong)[1]["state"] == "clarify"
    assert lessons() == [orig, following]
    with sessions() as db:
        seen = ch.snapshot(db, owner)
    first = adjust(seen)[1]
    assert first["state"] == "applied" and first["lesson_id"] == slot
    assert first["when"].endswith("周三 14:30") and first["remind_when"].endswith("14:25")
    assert first["ends"] - first["starts"] == orig["ends"] - orig["starts"]
    assert adjust(seen)[1]["id"] == first["id"]
    updated, next_week = lessons()
    assert updated["change"]["id"] == first["id"] and next_week == following
    undo = path + "changes/" + first["id"] + "/undo"
    login(1)
    assert client.post(undo).status_code == 404
    login(0)
    assert client.post(undo).raise_for_status().json()["state"] == "undone"
    client.post(undo).raise_for_status()
    assert lessons() == [dict(orig, revision=orig["revision"]+2), following]
    assert adjust(seen)[1]["state"] == "clarify"

    second = adjust()[1]
    client.put(path + "lessons/" + slot, json=dict(starts="2027-01-06T15:30+08:00",
               ends="2027-01-06T17:05+08:00", location="学生后来换的教室")).raise_for_status()
    assert "change" not in lessons()[0]
    assert client.post(path + "changes/" + second["id"] + "/undo").status_code == 409
    assert lessons()[0]["location"] == "学生后来换的教室"

    schedule("另一门课", "2027-01-07T14:00", "2027-01-07T15:00", 1)
    before = lessons()
    reason, action = adjust(old_day="本周三", old_period="下午", new_day="本周四",
                            notice="本周三下午的信息论与编码基础调整至本周四14:30，改到未来学习大楼309。")
    assert "冲突" in reason and action["state"] == "clarify"
    assert lessons() == before
