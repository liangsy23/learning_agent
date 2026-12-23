"""Consecutive checkpoints for the same synthetic students. See DEMO.md for the order."""

import argparse
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlparse
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright
from productivity_boundary import demo_services, logged_in, turn
from productivity_browser import click, lesson, login
from productivity_fixture import index_asset, require_lab, transcript
from productivity_teaching import correct_answer
from sqlalchemy import select, update

from learning import class_worker
from learning.db import sessions
from learning.workspace_schema import activities

NOTE = "圆图上先找等电阻圆。\n再顺着电抗弧检查符号。"
MATCH = "怎么做才能判断端口是否匹配？"


def worker(api, s, mark):
    key = s["recording"]

    def read():
        return next(r for r in api.get("classroom/recordings").raise_for_status().json() if r["id"] == key)

    def plan():
        return api.post("classroom/marks/" + mark + "/route", json={}).raise_for_status().json()

    async def recognize(path):
        assert path.name == key and path.stat().st_size == read()["size"]
        return transcript()

    def model(_, payload):
        if payload["start_segment"] == 0:
            assert len(payload["transcript"]) == 60 and "归一化阻抗" in payload["pages"]["13"]
            return {
                "items": [
                    {
                        "segment": 59,
                        "topic": "读图",
                        "quote": "从图上读出归一化阻抗",
                        "page": 13,
                        "page_quote": "归一化阻抗",
                    }
                ]
            }
        assert payload["start_segment"] == 60 and payload["context"][-1]["segment"] == 59
        return {
            "items": [
                {"segment": 1, "topic": "下一步", "quote": "接着讲驻波比", "page": 15, "page_quote": "驻波比"}
            ]
        }

    if read()["status"] == "queued":
        assert plan()["mark"]["audio"] is None
        with (
            patch.object(class_worker, "transcribe", recognize),
            patch.object(class_worker, "analyze_batch", model),
        ):
            with ThreadPoolExecutor(max_workers=1) as pool:
                for stage in ("transcribed", "ready"):
                    assert pool.submit(class_worker.work_once, key).result()
                    assert read()["status"] == stage
    assert read()["segments"] == transcript()
    entries = read()["evidence"]
    assert [r["segment"] for r in entries if r["material_id"] == s["files"]["slides"]] == [59, 61]
    linked = {r["link_id"] for r in entries if r["segment"] == 59}
    assert len(linked) == 3
    report = plan()
    assert report["mark"]["audio"]["segment"] == 59
    assert {item["link_id"] for item in report["mark"]["audio"]["links"]} == linked
    assert [[v["page"] for v in x["links"]] for x in report["steps"]] == [
        [86, 87, 88],
        [12, 13, 14],
        [155, 156, 157],
        [2],
        [89],
    ]
    assert [x["action"] for x in report["practice"]] == ["read"]
    return report


def write_and_answer(page, api, s, shot):
    click(page, "回到补读")
    panel = page.locator(".lesson-review")
    book = panel.locator(".lesson-steps li").nth(2)
    book.locator("summary").click()
    start = book.locator(".lesson-excerpt").first
    asset = s["files"]["supplement"]

    def annotation():
        return (
            api.get(f"workspace/materials/{asset}", params={"page": 155})
            .raise_for_status()
            .json()["annotation"]
        )

    for i, line in enumerate(NOTE.splitlines()):
        if line in annotation():
            continue
        click(start, "追加批注")
        if i:
            expect(start).to_contain_text(NOTE.splitlines()[0])
        start.get_by_label("追加内容").fill(line)
        click(start, "写回原页")
        expect(start.get_by_label("追加内容")).to_have_count(0)
        expect(panel).to_contain_text("已将补记追加到")
    assert annotation() == NOTE
    shot("original-note")
    with page.expect_response(
        lambda r: r.url.endswith("/action") and r.request.post_data_json["kind"] == "quiz"
    ) as receipt:
        panel.get_by_role("button", name="练习 ·").first.click()
    assert receipt.value.ok, receipt.value.status
    activity = receipt.value.json()["activity_id"]
    path = "workspace/activities/" + activity
    pending = api.get(path).raise_for_status().json()
    assert "correct" not in pending["product"] and pending["source"]["asset_id"] == s["files"]["homework"]
    item = page.locator(".practice-card").filter(has_text="等电阻圆 0.9").first
    item.locator(".practice-choices button").filter(has_text="0.9+j0.4").click()
    item.locator(".work-help select").select_option("none")
    click(item, "＋ 写下思路")
    reason = "误把下半平面当成正号。"
    item.get_by_label("我的思路").fill(reason)
    item.locator(".practice-primary").first.click()
    review = item.locator(".practice-review")
    expect(review).to_contain_text("所以虚部为负")
    review.locator("summary").click()
    click(review, "看过提示")
    expect(review).to_contain_text("已记录")
    original = api.get(path).raise_for_status().json()
    assert original["answer"]["correct"] is False and original["answer"]["reason"] == reason
    assert original["reflection"]["kind"] == "hint"
    shot("feedback")
    # Place ONLY this fresh synthetic answer on the autumn timeline. The two
    # later independent attempts already exist at -85 and -54 days in the demo.
    with sessions.begin() as db:
        row = (
            db.execute(
                select(activities).where(
                    activities.c.id == activity,
                    activities.c.owner == s["owner"],
                    activities.c.source["asset_id"].as_string() == s["files"]["homework"],
                )
            )
            .mappings()
            .one()
        )
        stamp = time.time_ns() // 1_000_000 - 95 * 86_400_000
        assert row.answer["reason"] == reason and row.answer["correct"] is False
        db.execute(
            update(activities)
            .where(activities.c.id == row.id, activities.c.owner == s["owner"])
            .values(
                created=stamp - 10000,
                answered_at=stamp,
                touched_at=stamp + 1,
                answer=dict(row.answer, submitted_at=stamp),
                reflection=dict(row.reflection, at=stamp + 1),
            )
        )
    result = api.get("assistant/evidence/quiz:" + activity).raise_for_status().json()
    assert result["state"] == "assisted" and result["correct"] is False
    return activity


def first_semester(args, api, s, traces):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("ALAN_CHROMIUM", "/usr/bin/chromium"))
        try:
            page, account, errors = login(browser, args.web, args.data, 1340, "independent")
            assert account == s

            def shot(slug):
                if args.screenshots:
                    page.screenshot(path=args.screenshots / f"semester-{slug}.png")

            try:
                mark = lesson(page, s, shot, after_mark=lambda key: worker(api, s, key))
                activity = write_and_answer(page, api, s, shot)
                assert not errors and any(session.startswith("study-") for session, _ in traces)
            except Exception:
                shot("failed")
                raise
        finally:
            browser.close()
    print("PASS queued recording, marks, transcription, exact path, original notes and quiz")
    return {"mark": mark, "activity": activity}


def revised_notice(api, s, result):
    path = "classroom/marks/" + result["mark"]
    course = "classroom/lessons/" + s["lesson"] + "/reading"
    choice = api.get(course).raise_for_status().json()
    before = api.post(path + "/route", json={}).raise_for_status().json()
    original_answer = (
        api.get("workspace/activities/" + result["activity"]).raise_for_status().json()["answer"]
    )
    assert [r["action"] for r in before["practice"]] == ["read"]
    correction = "更正，今年期末圆图推导也要求。"
    asset = (
        api.post(
            "files", params={"course_id": s["course"], "name": "本课更正.txt"}, content=correction.encode()
        )
        .raise_for_status()
        .json()["id"]
    )
    index_asset(s["owner"], asset)
    old = [
        {key: doc[key] for key in ("material_id", "file_revision", "role", "printed_offset")}
        for doc in choice["sources"]
    ]
    notice = {"material_id": asset, "file_revision": asset, "role": "notice"}
    changed = (
        api.put(course, json={"revision": choice["revision"], "sources": old + [notice]})
        .raise_for_status()
        .json()
    )
    try:
        after = api.post(path + "/route", json={}).raise_for_status().json()
        assert [r["action"] for r in after["practice"]] == ["read", "derive"]
        assert [r["page"] for r in after["steps"][2]["links"]] == [155, 156, 157, 158]
        for i in (0, 1, 3, 4):
            assert [r["page"] for r in after["steps"][i]["links"]] == [
                r["page"] for r in before["steps"][i]["links"]
            ]
        assert before["version"] != after["version"]
        rejected = api.post(
            path + "/action",
            json={
                "kind": "open",
                "request_id": str(uuid4()),
                "version": before["version"],
                "link_id": before["steps"][2]["links"][0]["link_id"],
            },
        )
        assert rejected.status_code == 409
        assert api.get("workspace/activities/" + result["activity"]).json()["answer"] == original_answer
    finally:
        api.put(course, json={"revision": changed["revision"], "sources": old}).raise_for_status()
    print(
        "PASS revised teacher notice extends reading and adds derivation, invalidates the old route, preserves original answer"
    )


def before_experiment(api, s, result):
    taught = api.post("agent/current", json={}).raise_for_status().json()
    data = taught["messages"][-1]["data"]
    assert data["teaching"]["stage"] == "skip" and "opportunity" not in data
    assert not api.get("agent/opportunities").raise_for_status().json()["items"]
    revised_notice(api, s, result)
    _, message = turn(api, s, MATCH)
    key = message["run_id"]
    path = "agent/teaching/" + key
    first = api.get(path).raise_for_status().json()
    assert first["stage"] == "probe" and not first["records"]
    reply = (
        api.post(
            path + "/answer",
            json={
                "revision": first["revision"],
                "request_id": str(uuid4()),
                "choice": correct_answer(key),
                "reason": "虚部归零后还要检查实部。",
                "assistance": "none",
            },
        )
        .raise_for_status()
        .json()
    )
    assert reply["stage"] == "resume"
    print("PASS urgent task quiet, first independent pre-lab probe recorded")
    return {"pre_lab": key}


def after_restart(api, s, result, traces):
    pre_lab = api.get("agent/teaching/" + result["pre_lab"]).raise_for_status().json()
    assert pre_lab["stage"] == "resume"
    old = api.get("assistant/evidence/quiz:" + result["activity"]).raise_for_status().json()
    assert old["correct"] is False and old["state"] == "assisted"
    origin = (
        api.get("workspace/materials/" + s["files"]["supplement"], params={"page": 155})
        .raise_for_status()
        .json()
    )
    assert origin["annotation"] == NOTE
    assert worker(api, s, result["mark"])["mark"]["offset_ms"] == 59500
    saved = api.get("agent/opportunities").raise_for_status().json()["items"]
    assert len(saved) == 1
    trial = api.get("agent/opportunities/" + saved[0]["opportunity_id"]).raise_for_status().json()
    assert (
        trial["state"] == "done"
        and trial["template"] == "impedance"
        and all(x["correct"] for x in trial["evaluation"])
    )
    _, message = turn(api, s, MATCH)
    path = "agent/teaching/" + message["run_id"]
    now = api.get(path).raise_for_status().json()
    assert now["stage"] == "skip" and len(now["records"]) == 2
    assert any("按新的已知量重新判断" in p for _, p in traces)
    record = next(r for r in now["records"] if r["id"].startswith("experiment:"))
    key = "assistant/evidence/" + record["id"]
    detail = api.get(key).raise_for_status().json()
    assert detail["skill_id"] == "impedance.match"
    disputed = (
        api.patch(key, json={"revision": detail["revision"], "kind": "disputed"}).raise_for_status().json()
    )
    assert api.get(path).status_code == 409
    _, changed = turn(api, s, MATCH)
    assert changed["data"]["teaching"]["stage"] == "probe"
    api.patch(key, json={"revision": disputed["revision"], "kind": "clear"}).raise_for_status()
    _, restored = turn(api, s, MATCH)
    assert restored["data"]["teaching"]["stage"] == "skip"
    print(
        "PASS restart, retained work and original answers, probe -> experiment -> skip -> dispute -> probe -> clear -> skip"
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=["lesson", "before", "after"])
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--web", default="http://127.0.0.1:15476")
    args = parser.parse_args()
    require_lab()
    assert args.web == f"http://127.0.0.1:{urlparse(args.web).port}"
    if args.screenshots:
        args.screenshots.mkdir(mode=0o700, parents=True, exist_ok=True)
    progress = args.data / "journey.json"
    with demo_services(args.data) as (accounts, traces):
        s = accounts["independent"]
        with logged_in(args.data, s) as api:
            if args.phase == "lesson":
                result = first_semester(args, api, s, traces["independent"])
                progress.write_text(json.dumps(result))
            elif args.phase == "before":
                result = json.loads(progress.read_text())
                result.update(before_experiment(api, s, result))
                progress.write_text(json.dumps(result))
            else:
                after_restart(api, s, json.loads(progress.read_text()), traces["independent"])


if __name__ == "__main__":
    main()
