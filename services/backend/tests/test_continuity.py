"""Real PostgreSQL, HTTP and chat turn acceptance for personal continuation."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import time
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select, update

from learning import agent_worker, study_continuation as chat, study_progress as evidence
from learning.advice_api import _stored_settings_map, _write_settings_map
from learning.advice_schema import schedule
from learning.agent_schema import conversations, runs
from learning.assessment_scope import assessments
from learning.classroom_schema import courses, personal_evidence, recordings, terms
from learning.db import Asset, User, sessions
from learning.desktop_schema import note_revisions, term_settings
from learning.library_schema import documents, pages
from learning.study_suggestions import Plan, decide
from learning.workspace_schema import activities, appearances, notes
from test_practice_chat import ITEMS, issue, start, student  # noqa: F401

URL = "/api/agent/study-now"
DAY = 86400
PRODUCT = {"version": 1, "question": "为什么选这个选项？", "options": ["甲", "乙", "丙", "丁"],
           "correct": 1, "explanation": "不要在推荐里显示解析"}


def uid():
    return str(uuid4())


@pytest.fixture
def case(accounts, student):
    owner = "unknown"
    with sessions.begin() as db:
        owner = db.scalar(select(User.id).where(User.name == accounts[0][0]))
        term, course = uid(), uid()
        db.execute(terms.insert().values(id=term, owner=owner, name="秋季"))
        db.execute(courses.insert().values(id=course, owner=owner, term_id=term, name="通信原理"))
        _write_settings_map(db, owner, dict(quiet_from=0, quiet_to=0))
    return owner, course, int(time.time())


def store(db, owner, course, when=None, **fields):
    key = uid()
    data = dict(id=key, owner=owner, kind="quiz", source={"course_id": course} if course else {},
                created=(when or int(time.time())) * 1000, product=PRODUCT,
                touched_at=when * 1000 if when else None)
    if "correct" in fields:
        correct = fields.pop("correct")
        data.update(answer={"choice": int(correct), "correct": correct, "reason": "这行是我的私有理由"},
                    answered_at=when * 1000)
    db.execute(activities.insert().values(**{**data, **fields}))
    return key


def read(client, manual=False, **params):
    response = client.get(URL, params={"manual": manual, **params})
    response.raise_for_status()
    return response.json()


def press(client, item, action):
    return client.post(URL + "/" + item["id"], json={"action": action})


def talk(client, text, path=None, **kwargs):
    key, lease, path = start(client, text, path.rsplit("/", 1)[-1] if path else None, **kwargs)
    with sessions() as db:
        payload = db.scalar(select(runs.c.payload).where(runs.c.id == key))
        assert "study_action" in payload, text
    asyncio.run(agent_worker.execute(key, lease))
    return client.get(path).json()["messages"][-1], path


def test_draft_owner_delay_exit_and_live_click(case, client, student):
    owner, course, now = case
    with sessions.begin() as db:
        store(db, owner, course)  # created, never touched
        store(db, owner, course, now - 1100, draft={"revision": 1, "skipped": True, "choice": 1})
        store(db, owner, course, now - 1200, draft={"revision": 1, "reason": "  "})
        key = store(db, owner, course, now - 2, draft={"revision": 1, "choice": 0, "reason": "没写完的推导"})
    assert read(client)["item"] is None
    assert read(client, True, minutes=1)["item"] is None
    item = read(client, True)["item"]
    assert item["kind"] == "draft" and "没写完" not in str(item)
    assert "explanation" not in str(item) and "correct" not in str(item)
    student(1)
    assert not read(client, True)["item"]
    assert press(client, item, "open").status_code == 409
    student()
    activity = press(client, item, "open").json()["activity"]
    assert activity["id"] == key and activity["draft"]["choice"] == 0
    assert activity["draft"]["reason"] == "没写完的推导" and "correct" not in activity["product"]
    client.post(ITEMS + "/" + key + "/answer", json={"revision": 1, "choice": 1}).raise_for_status()
    assert press(client, item, "open").status_code == 409 and not read(client, True)["item"]


def test_replay_reuses_blank_retires_exact_family_and_honors_self_report(case, client):
    owner, course, now = case
    with sessions.begin() as db:
        root = store(db, owner, course, now - DAY, correct=False)
    item = read(client)["item"]
    assert item["kind"] == "retry" and "私有" not in str(item)
    with ThreadPoolExecutor(2) as pool:
        first, second = pool.map(lambda _: press(client, item, "open").json()["activity"], range(2))
    assert first == second and first["id"] != root and first["answer"] is None
    assert set(first["product"]) == {"options", "version", "question"}
    url = ITEMS + "/" + first["id"]
    submitted = client.post(url + "/answer", json={"choice": 1, "reason": "重做的想法"}).json()
    assert submitted["answer"]["correct"] and not read(client, True)["item"]
    assert client.get(ITEMS + "/" + root).json()["answer"]["reason"] == "这行是我的私有理由"
    assert press(client, item, "open").status_code == 409
    reflection = url + "/reflection"
    for _ in range(2):
        updated = client.post(reflection, json={"kind": "guess", "revision": 0}).json()
        assert updated["reflection"]["revision"] == 1 and updated["answer"] == submitted["answer"]
    assert "蒙" in read(client, True)["item"]["reason"]
    assert not read(client)["item"]
    assert client.post(reflection, json={"kind": "clear", "revision": 0}).status_code == 409
    client.post(reflection, json={"kind": "disputed", "revision": 1}).raise_for_status()
    assert not read(client, True)["item"]
    client.post(reflection, json={"kind": "clear", "revision": 2}).raise_for_status()
    text = talk(client, "我最近一周练得怎么样？")[0]["text"]
    assert "选对 1 道" in text and "后来" in text
    assert client.post(reflection, json={"kind": "hint", "revision": 3}).is_success
    assert "提示" in read(client, True)["item"]["reason"]


def test_graph_zero_edge_same_page_different_idea(case, client):
    owner, course, now = case
    source = dict(activity_id=uid(), edge_index=0, course_id=course)
    with sessions.begin() as db:
        store(db, owner, course, now - DAY, source=source, correct=False)
        store(db, owner, course, now - 2400, source={**source, "edge_index": 1}, correct=True)
    assert read(client)["item"]["kind"] == "retry"
    with sessions.begin() as db:
        store(db, owner, course, now - 100, source=source, correct=True)
    assert read(client, True)["item"] is None


def test_chat_link_follows_same_draft_across_devices_never_a_different_answer(case, client, student):
    owner, course, now = case
    with sessions.begin() as db:
        key = store(db, owner, course, now - 3600, draft={"choice": 0, "revision": 1})
    msg, path = talk(client, "我还有五分钟，先学什么？")
    link = msg["data"]["study_now"]
    assert "target" not in link and link["anchor"] == msg["run_id"]
    post = URL + "/" + link["id"]
    payload = {"anchor": link["anchor"], "action": "open"}
    client.post(ITEMS + "/" + key + "/answer", json={"revision": 1, "choice": 1}).raise_for_status()
    with sessions.begin() as db:
        store(db, owner, course, now - 7200, draft={"choice": 2, "revision": 1})
    assert press(client, link, "open").status_code == 409
    assert client.post(post, json={**payload, "anchor": uid()}).status_code == 409
    assert client.get(path).json()["messages"][-1]["data"]["study_now"]["action"] == "回看原答"
    assert client.post(post, json=payload).json()["activity"]["id"] == key
    student(1)
    assert client.post(post, json=payload).status_code == 409
    student()
    with sessions.begin() as db:
        db.execute(conversations.update().where(conversations.c.id == path.split("/")[-1]).values(archived=True))
    assert client.post(post, json=payload).status_code == 409


def test_only_visible_counts_twice_ignored_and_controlled_return(case, client):
    owner, course, now = case
    with sessions.begin() as db:
        key = store(db, owner, course, now - 3600, draft={"choice": 0, "revision": 1})
    item = read(client)["item"]
    assert item == read(client)["item"]
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(appearances).where(appearances.c.owner == owner)) == 0
    for _ in range(2):
        press(client, item, "seen").raise_for_status()
    assert read(client)["item"] is None and read(client, True)["item"] == item
    with sessions.begin() as db:
        def show(when):
            return Plan(db, owner, now + when).view()["item"]
        assert show(3601) is None
        assert show(13 * 3600) == item
        decide(db, owner, item["id"], "seen", now + 13 * 3600)
        assert show(2 * DAY) is None
        assert show(5 * DAY) is None
        db.execute(update(activities).where(activities.c.id == key).values(
            draft={"choice": 0, "revision": 2}, touched_at=(now + DAY) * 1000))
        assert show(DAY + 601)["id"] != item["id"]


@pytest.mark.parametrize("first_hour,same_day", [(8, True), (20, False)])
def test_each_impression_counts_on_its_local_day(case, first_hour, same_day):
    owner, course, _ = case
    first = int(datetime(2026, 12, 12, first_hour, tzinfo=ZoneInfo("Asia/Shanghai")).timestamp())
    second = first + 12 * 3600
    with sessions.begin() as db:
        _write_settings_map(db, owner, dict(quiet_from=0, quiet_to=0, daily_limit=2))
        store(db, owner, course, first - 3600, draft={"choice": 0, "revision": 1})
        key = Plan(db, owner, first).view()["item"]["id"]
        decide(db, owner, key, "seen", first)
        assert Plan(db, owner, second).view()["item"]["id"] == key
        decide(db, owner, key, "seen", second)
        decide(db, owner, key, "seen", second)  # A racing second device.
        decide(db, owner, key, "later", second + 1)
        decide(db, owner, key, "undo_later", second + 2)
        store(db, owner, course, second, draft={"choice": 1, "revision": 1})
        later = second + 3601
        assert (Plan(db, owner, later).pick() is None) == same_day
        assert Plan(db, owner, later, manual=True).pick()
        assert Plan(db, owner, first + DAY + 1).pick()


def test_course_mute_rest_and_exam_are_separate_from_retries(case, client, student):
    owner, course, now = case
    with sessions.begin() as db:
        store(db, owner, course, now - DAY, correct=False)
    item = read(client)["item"]
    press(client, item, "mute").raise_for_status()
    current = read(client, True)
    assert not current["item"] and current["muted"][0]["course"] == "通信原理"
    unmute = f"{URL}/courses/{course}/resume"
    student(1)
    assert client.post(unmute).status_code == 404
    student()
    client.post(unmute).raise_for_status()
    assert read(client)["item"] == item
    with sessions.begin() as db:
        _write_settings_map(db, owner, {"rest_until": now + 5000})
        assert not Plan(db, owner, now).items
        assert Plan(db, owner, now, manual=True).pick()
        db.execute(assessments.insert().values(owner=owner, id=uid(), declaration="独立考试"))
    assert read(client, True)["restricted"]
    assert press(client, item, "open").status_code == 409
    with sessions.begin() as db:
        db.execute(assessments.delete().where(assessments.c.owner == owner))
        _write_settings_map(db, owner, {"quiet_from": 0, "quiet_to": 0})
    press(client, item, "later").raise_for_status()
    assert read(client, True)["item"] is None
    with sessions.begin() as db:
        assert Plan(db, owner, now + 3 * 3600 + 5).pick()
        decide(db, owner, item["id"], "dismiss", now + 3 * 3600 + 5)
        assert not Plan(db, owner, now + DAY, manual=True).pick()


def test_pdf_badge_never_imports_a_file_and_only_reads_the_owners_page(case, client, student, monkeypatch):
    from learning import workspace
    from learning.db import Binding
    from learning.workspace_schema import materials

    owner, course, _ = case
    key = uid()
    with sessions.begin() as db:
        db.add(Asset(id=key, owner=owner, course_id=course, name="扫描教材.pdf", size=20000000))
        origin = db.get(Binding, owner).deeptutor
    calls = []

    def marks(method, url, **kwargs):
        calls.append((method, url))
        return [{"annotation_id": workspace.annotation_id(key, 2), "note": "注意单位"}]

    monkeypatch.setattr(workspace, "upstream", marks)
    monkeypatch.setattr(workspace, "mapped_material", lambda *a, **kw: pytest.fail("unexpected document import"))

    def badge(n):
        return client.get(f"/api/workspace/materials/{key}?page={n}&annotation_only=true")

    first = badge(2).raise_for_status().json()
    with sessions() as db:
        assert workspace.existing_mark(db, owner, key, 2) == first
    assert first["annotation"] == "" and first["page"] == 2 and "text" not in first and not calls
    student(1)
    assert badge(2).status_code == 404
    student()
    with sessions.begin() as db:
        assert not db.scalar(select(materials.c.id).where(materials.c.asset_id == key))
        db.execute(materials.insert().values(id=uid(), asset_id=key, owner=owner, origin=origin,
            upstream="sample", pages=353, unit="page"))
    assert badge(354).status_code == 422 and not calls
    # The HTTP fixture is a separate server. Exercise the fake upstream in
    # this process while keeping ownership and page validation over HTTP.
    with sessions() as db:
        other = workspace.existing_mark(db, owner, key, 1)
        saved = workspace.existing_mark(db, owner, key, 2)
    assert other["annotation"] == "" and other["annotation_version"] == first["annotation_version"]
    assert saved["annotation"] == "注意单位" and saved["annotation_version"] != first["annotation_version"]
    assert calls == [("GET", origin + "/api/reading/materials/sample/annotations")] * 2
    student(1)
    assert badge(2).status_code == 404 and len(calls) == 2


def test_class_exact_page_changes_and_no_alphabetical_fallback(case, client):
    owner, course, now = case
    asset, lesson = uid(), uid()
    with sessions.begin() as db:
        db.add(Asset(id=asset, owner=owner, course_id=course, name="上学期课件.pdf", size=1500))
        db.flush()
        db.execute(schedule.insert().values(id=lesson, course_id=course, owner=owner, starts=now + 500,
            ends=now + 5100, chapter="第 18 页", cancelled=False, teacher="刘老师", location="二教 306",
            revision=1, week_pattern="all", teaching_week=3))
    assert read(client)["item"] is None
    with sessions.begin() as db:
        db.execute(update(schedule).where(schedule.c.id == lesson).values(material_id=asset))
        db.execute(documents.insert().values(asset_id=asset, revision=1, state="ready", attempts=1, after=0))
        db.execute(pages.insert().values(asset_id=asset, page=18, body="互信息是指两个随机变量之间共享的信息量。", folded=""))
    item = read(client)["item"]
    assert item["kind"] == "preview" and item["source"]["page"] == 18
    assert "二教 306" in item["reason"] and item["pack"]["answer"] == "互信息"
    assert "互信息" not in item["pack"]["prompt"]
    assert client.get("/api/advice/study-suggestions").json()[0]["source"]["asset_id"] == asset
    with sessions.begin() as db:
        db.execute(update(schedule).where(schedule.c.id == lesson).values(revision=2, location="三教"))
    assert press(client, item, "open").status_code == 409
    assert "三教" in read(client)["item"]["reason"]
    with sessions.begin() as db:
        db.execute(update(schedule).where(schedule.c.id == lesson).values(cancelled=True))
    assert not read(client, True)["item"]


def test_natural_turns_pinned_reflection_automatic_week_and_resume(case, client):
    _, path = issue(client)
    [item] = client.get(path).json()["messages"][-1]["data"]["activities"]
    url = ITEMS + "/" + item["id"]
    client.post(url + "/answer", json={"choice": 1}).raise_for_status()
    msg, _ = talk(client, "刚才这道题我是蒙的。", path)
    assert "蒙" in msg["text"] and msg["data"]["study_receipt"] == item["id"]
    answer = client.get(url).json()
    assert answer["reflection"]["kind"] == "guess" and answer["answer"]["correct"]
    msg, _ = talk(client, "我还有五分钟，先学什么？", path)
    assert "蒙" in msg["text"] and msg["data"]["study_now"]["id"] == read(client, True)["item"]["id"]
    msg, _ = talk(client, "为什么推荐这个？", path)
    assert "蒙" in msg["text"] and "依据" in msg["text"]
    msg, _ = talk(client, "这条建议晚点再说", path)
    assert "3 小时" in msg["text"] and not read(client, True)["item"]
    with sessions.begin() as db:
        db.execute(conversations.update().where(conversations.c.id == path.rsplit("/", 1)[-1]).values(archived=True))
        facts = evidence.progress(db, case[0], int(time.time()), {})
        assert not facts["history"]
        k = store(db, case[0], case[1], case[2] - 30, draft={"revision": 1, "choice": 0})
    msg, _ = talk(client, "上次没交的题接着做")
    assert msg["data"]["activities"][0]["id"] == k and "correct" not in str(msg["data"])


@pytest.mark.parametrize("text", ["把这句话翻译成英语：这题我是蒙的", "如果我说这题蒙的呢", "这题我是蒙的吗？",
    "这题我不是蒙的", "我有五分钟，请讲一下互信息", "为什么别人会推荐这个算法", "老师说这道题有问题",
    "这题看过提示和没看过提示有什么区别", "怎么取消上一题的标记", "“我还有五分钟”"])
def test_never_hijack_or_edit_speech(text):
    assert chat.intent(text) is None


def test_reading_reopens_do_not_invent_new_progress(case, client):
    owner, course, now = case
    asset = uid()
    with sessions.begin() as db:
        db.add(Asset(id=asset, owner=owner, course_id=course, name="线性代数.pdf", size=100))
    ref = {"asset_id": asset, "course_id": course, "page": 5}
    for pos in (30, 80):
        client.put("/api/workspace/reading-state", json={"source": ref, "position": pos}).raise_for_status()
        with sessions.begin() as db:
            old = _stored_settings_map(db, owner)
            if pos == 30:
                _write_settings_map(db, owner, {**old, "reading_changed_at": now - 1900})
            else:
                assert old["reading_changed_at"] == now - 1900
    item = read(client)["item"]
    assert item["kind"] == "reading" and item["source"]["page"] == 5
    with sessions.begin() as db:
        db.delete(db.get(Asset, asset))
    assert press(client, item, "open").status_code == 409 and not read(client, True)["item"]


def test_note_revisions_old_terms_and_different_owner_files_never_suggest(case, client, accounts):
    owner, course, now = case
    with sessions.begin() as db:
        other = db.scalar(select(User.id).where(User.name == accounts[0][1]))
        asset = uid()
        db.add(Asset(id=asset, owner=other, name="别人的作业.pdf", size=11))
        db.flush()
        store(db, owner, course, now - DAY, correct=False, source={"asset_id": asset})
        note = uid()
        db.execute(notes.insert().values(id=note, owner=owner, source={"course_id": course},
                                         origin="local", document="new"))
        store(db, owner, course, now - DAY, correct=False, source={"note_id": note, "note_revision": 1})
        assert Plan(db, owner, now).pick()["item"]["course_id"] == course
        db.execute(note_revisions.insert().values(id=uid(), owner=owner, note_id=note, revision=1,
                                                  title="之前的笔记", content="旧内容", created=now))
        assert not Plan(db, owner, now, manual=True).items
        term = db.scalar(select(courses.c.term_id).where(courses.c.id == course))
        db.execute(term_settings.insert().values(term_id=term,
            starts_on=datetime.now().date() - timedelta(days=180), teaching_weeks=12))
        store(db, owner, course, now - DAY, correct=False)
    assert not read(client)["item"]
    assert read(client, True)["item"]["term"] == "秋季"


def test_recorded_doubt_has_an_exact_offset_and_no_private_audio_transcript(case, client):
    owner, course, now = case
    lesson, rec = uid(), uid()
    with sessions.begin() as db:
        db.execute(schedule.insert().values(id=lesson, course_id=course, owner=owner, starts=now - 6800,
            ends=now - 3600, chapter="", cancelled=False, teacher="", location="",
            revision=1, week_pattern="all", teaching_week=3))
        db.execute(recordings.insert().values(id=rec, owner=owner, lesson_id=lesson, size=20, received=20,
            sha256="1" * 64, status="ready", segments=[{"start_ms": 0, "text": "开始"},
                                                        {"start_ms": 80500, "text": "不在首页显示原话"}]))
        db.execute(personal_evidence.insert().values(id=uid(), owner=owner, recording_id=rec,
                                                     kind="student_question", segment=1))
    item = read(client)["item"]
    assert item["source"]["start_ms"] == 80500 and "01:20" in item["reason"] and "原话" not in str(item)
    assert press(client, item, "open").json()["source"]["segment"] == 1
    with sessions.begin() as db:
        db.execute(personal_evidence.delete().where(personal_evidence.c.recording_id == rec))
    assert press(client, item, "open").status_code == 409


def test_cards_and_short_budget_resume_as_recorded_not_as_guessed(case, client):
    owner, course, now = case
    with sessions.begin() as db:
        store(db, owner, course, now - 7200, draft={"revision": 1, "choice": 0})
        key = store(db, owner, course, now - DAY, kind="flashcards",
            product={"cards": [{"front": "甲", "back": "A"}, {"front": "乙", "back": "B"}]},
            answer={"revision": 1, "remembered": {"1": False}})
    assert read(client)["item"]["kind"] == "draft"
    item = read(client, True, minutes=1)["item"]
    assert item["kind"] == "cards"
    msg, _ = talk(client, "只有一分钟，先看什么？")
    assert msg["data"]["study_now"]["id"] == item["id"]
    url = ITEMS + "/" + key + "/recall"
    for i in (1, 0):
        client.post(url, json={"index": i, "remembered": True, "revision": 2 - i}).raise_for_status()
    assert not read(client, True, minutes=1)["item"]


def test_review_inspection_respects_scope_recency_and_changed_source(case, client, student):
    owner, course, now = case
    url = "/api/agent/study-week"
    with sessions.begin() as db:
        store(db, owner, None, now - DAY, correct=False)
        key = store(db, owner, course, now - 2 * DAY, correct=True,
                    reflection={"kind": "hint", "revision": 1})
        stale = store(db, owner, course, now - 8 * DAY, correct=False)
        other = store(db, owner, course, now - DAY, correct=False, variant_of=key)
        store(db, owner, course, now - 8600, correct=True, variant_of=key)
    msg, path = talk(client, "通信原理最近练得怎么样？")
    anchor = {"anchor": msg["data"]["study_week"]}
    assert len(client.get(url).json()["records"]) == 4
    summary = client.get(url, params=anchor).json()
    assert "私有" not in str(summary) and "解析" not in str(summary)
    assert "选对 2 道" in summary["summary"]
    assert len(summary["records"]) == 3 and summary["records"][-1]["flag"] == "hint"
    assert {r["id"] for r in summary["records"] if r["changed"]} == {key, other}
    assert client.get(url + "/" + key, params=anchor).json()["answer"]["correct"]
    assert client.get(url + "/" + stale, params=anchor).status_code == 409
    student(1)
    assert client.get(url, params=anchor).status_code == 404
    assert client.get(url + "/" + key).status_code == 409
    student()
    with sessions.begin() as db:
        db.execute(conversations.update().where(conversations.c.id == path.split("/")[-1]).values(archived=True))
    assert client.get(url, params=anchor).status_code == 404
    with sessions.begin() as db:
        db.execute(assessments.insert().values(owner=owner, id=uid(), declaration="正在考核"))
    assert client.get(url).status_code == client.get(url + "/" + key).status_code == 409


def test_undo_recovers_same_recommendation_only_while_evidence_lives(case, client, student):
    owner, course, now = case
    with sessions.begin() as db:
        key = store(db, owner, course, now - 3600, draft={"revision": 1, "choice": 0})
    item = read(client)["item"]
    press(client, item, "later").raise_for_status()
    assert press(client, item, "undo_dismiss").status_code == 409
    student(1)
    assert press(client, item, "undo_later").status_code == 409
    student()
    for _ in range(2):
        assert press(client, item, "undo_later").json()["restored"] == item
    press(client, item, "dismiss").raise_for_status()
    client.post(ITEMS + "/" + key + "/answer", json={"revision": 1, "choice": 1}).raise_for_status()
    assert press(client, item, "undo_dismiss").json()["restored"] is None
    assert not read(client, True)["item"]
