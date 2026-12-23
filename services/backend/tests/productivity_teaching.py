"""Same actual task through the worker and both desktop and narrow browser layouts."""

import argparse
import os
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright
from productivity_boundary import demo_services, logged_in, turn
from productivity_browser import check_page, click, login
from productivity_fixture import require_lab
from sqlalchemy import select

from learning.db import sessions
from learning.teaching_schema import decisions


def correct_answer(run_id):
    # Test oracle only. The client never receives or selects this field from a payload.
    with sessions() as db:
        return db.scalar(select(decisions.c.exercise).where(decisions.c.run_id == run_id))["correct"]


def check_skip(page, shot):
    panel = page.locator(".work-teaching").last
    expect(panel).to_contain_text("从变化处开始")
    expect(panel.locator(".work-options")).to_have_count(0)
    panel.locator("summary").first.click()
    expect(panel.get_by_role("button", name="看原答")).to_have_count(2)
    panel.get_by_role("button", name="看原答").first.click()
    expect(panel.locator(".work-record")).to_contain_text("先找等电阻圆")
    shot("skip")
    click(page, "关于你")
    history = page.locator(".work-history")
    history.locator("summary").first.click()
    history.locator(".work-past summary").first.click()
    pin = history.get_by_role("button", name="收藏关键图", exact=True)
    if pin.count():
        pin.click()
    history.get_by_role("button", name="取消收藏").wait_for()
    history.get_by_role("button", name="已收藏").click()
    expect(history.locator(".work-past")).to_have_count(1)
    if not history.locator(".work-past").evaluate("el=>el.open"):
        history.locator(".work-past summary").first.click()
    expect(history.locator(".work-past")).to_contain_text("独立作答")
    shot("pinned")
    history.get_by_role("button", name="回看原页").first.click()
    check_page(page, 155)


def check_probe(page, key, shot):
    panel = page.locator(".work-teaching").last
    expect(panel).to_contain_text("先核对一步")
    image = panel.get_by_role("img", name="阻抗圆图上的红点")
    image.wait_for()
    assert image.evaluate("img=>img.naturalWidth") > 300
    before = image.get_attribute("src")
    seen = []

    def lost_once(route):
        data = route.request.post_data_json
        seen.append(data["request_id"])
        if len(seen) == 1:
            response = route.fetch()
            assert response.ok
            return route.abort()
        route.continue_()

    page.route("**/teaching/" + key + "/answer", lost_once)
    choice = (correct_answer(key) + 1) % 4
    panel.locator(".work-options button").nth(choice).click()
    panel.get_by_label("核对思路").fill("我先看了交点的横轴。")
    panel.locator(".work-help select").select_option("guess")
    shot("probe")
    submit = panel.get_by_role("button", name="核对这一步")
    submit.click()
    expect(panel.get_by_role("alert")).to_be_visible()
    submit.click()
    expect(panel).to_contain_text("只补这一步")
    assert len(seen) == 2 and seen[0] == seen[1]
    assert image.get_attribute("src") != before
    expect(panel).to_contain_text("电抗弧")
    panel.locator(".work-options button").nth(correct_answer(key)).click()
    panel.locator(".work-help select").select_option("none")
    submit.click()
    expect(panel).to_contain_text("接回原题")
    expect(panel.locator(".work-options")).to_have_count(0)
    page.reload()
    expect(page.locator(".work-teaching").last).to_contain_text("接回原题", timeout=30000)
    shot("resume")
    page.locator(".work-teaching").last.get_by_role("button", name="回到当前题目").click()
    check_page(page, 1)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--web", default="http://127.0.0.1:15476")
    args = parser.parse_args()
    require_lab()
    assert args.web == f"http://127.0.0.1:{urlparse(args.web).port}"
    if args.screenshots:
        args.screenshots.mkdir(mode=0o700, parents=True, exist_ok=True)
    with demo_services(args.data) as (students, traces), sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("ALAN_CHROMIUM", "/usr/bin/chromium"))
        try:
            for profile, width in [("independent", 1340), ("helped", 390), ("empty", 1340)]:
                with logged_in(args.data, students[profile]) as api:
                    _, msg = turn(api, students[profile])
                    key = msg["run_id"]
                    view = api.get("agent/teaching/" + key).raise_for_status().json()
                    assert "opportunity" not in msg["data"]
                    assert msg["data"]["teaching"]["stage"] == (
                        "skip" if profile == "independent" else "probe"
                    )
                    assert len(traces[profile]) == 2  # Agent + independent review
                    model_input = traces[profile][0][1]
                    if profile == "empty":
                        assert "先找等电阻圆" not in model_input and not view["records"]
                    else:
                        assert view["records"]
                        if any(r["id"].startswith("quiz:") for r in view["records"]):
                            assert "先找等电阻圆" in model_input
                page, _, errors = login(browser, args.web, args.data, width, profile, route="/")
                page.locator(".work-teaching .work-heading").last.wait_for()

                def shot(label, page=page, profile=profile):
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    if args.screenshots:
                        page.screenshot(path=args.screenshots / f"teaching-{profile}-{label}.png")

                if profile == "independent":
                    check_skip(page, shot)
                elif profile == "helped":
                    check_probe(page, key, shot)
                else:
                    page.locator(".work-teaching summary").first.click()
                    expect(page.get_by_role("button", name="看原答")).to_have_count(0)
                    shot("empty")
                assert not errors, errors
                page.close()
                print(
                    f"{profile} {width}: reviewed model input, teaching UI and authorized source passed",
                    flush=True,
                )
        finally:
            browser.close()


if __name__ == "__main__":
    main()
