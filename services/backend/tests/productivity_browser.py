"""Playwright checks against an isolated, seeded Web build. No API responses are mocked."""

import argparse
import json
import os
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright
from productivity_fixture import require_lab


def click(page, label):
    page.get_by_role("button", name=label, exact=True).first.click()


def login(browser, origin, folder, width, profile, route=None):
    account = json.loads((folder / "students.json").read_text())[profile]
    assert account["name"].startswith(f"demo-{profile}-")
    page = browser.new_page(viewport={"width": width, "height": 880}, locale="zh-CN")
    page.set_default_timeout(30_000)
    errors = []
    page.on("pageerror", lambda err: errors.append(type(err).__name__))
    page.goto(origin + (route or "/workspace?recording=" + account["recording"]))
    page.locator("[name=name]").fill(account["name"])
    page.locator("[name=password]").fill((folder / "password").read_text())
    page.locator("[name=password]").press("Enter")
    page.locator(".desktop-app").first.wait_for()
    return page, account, errors


def check_page(page, number):
    page.wait_for_function("n => new URLSearchParams(location.search).get('page') === String(n)", arg=number)
    expect(page.frame_locator('iframe[title="课件原页"]').locator("#page")).to_have_value(
        str(number), timeout=30_000
    )
    expect(page.get_by_role("button", name="这步没跟上")).to_be_enabled(timeout=30_000)


def lesson(page, account, shot, *, after_mark=None):
    page.wait_for_function("document.querySelector('audio')?.readyState >= 1")
    page.locator("audio").first.evaluate("e => e.currentTime=59.5")
    click(page, "标记此刻与补读")
    panel = page.locator(".lesson-review")
    expect(panel.get_by_role("button", name="刷新补读")).to_be_enabled(timeout=30_000)
    if "已选 1 份" in panel.inner_text():
        page.locator(".lesson-sources summary").click()
        for i, role in enumerate(("primary", "supplement", "homework"), 2):
            click(panel, "添加资料")
            panel.get_by_label(f"资料用途 {i}").select_option(role)
            panel.get_by_label(f"资料文件 {i}").select_option(account["files"][role])
        click(panel, "保存资料")
        panel.get_by_text("已按最新资料重新定位").wait_for()
        page.locator(".lesson-sources summary").click()
    panel.get_by_label("疑点所在文件").select_option(account["files"]["slides"])
    panel.get_by_label("物理页").fill("13")
    submit = "**/classroom/lessons/*/marks"
    attempts = []

    def interrupted(route):
        attempts.append(route.request.post_data_json["mark_id"])
        # Drop the response after the server has committed. The UI should reuse the key.
        response = route.fetch()
        assert response.ok
        route.abort()

    page.route(submit, interrupted, times=1)
    click(panel, "保存疑点")
    panel.get_by_role("alert").wait_for()
    with page.expect_request(lambda r: r.url.endswith("/marks") and r.method == "PUT") as second:
        click(panel, "保存疑点")
    assert attempts == [second.value.post_data_json["mark_id"]]
    panel.get_by_text("疑点已保存").wait_for()
    if after_mark:
        after_mark(attempts[0])
        click(panel, "刷新补读")
    expect(panel.locator(".lesson-steps li")).to_have_count(5)
    expect(panel.get_by_text("印页 143 · PDF 155", exact=True).first).to_be_visible()
    click(panel, "从前一句回听")
    assert 57 <= panel.locator(".lesson-sound audio").evaluate("e => {e.pause();return e.currentTime}") < 59.5
    if after_mark:
        refs = panel.locator(".lesson-audio-links")
        refs.locator("summary").click()
        expect(refs.get_by_role("button")).to_have_count(3)
        shot("audio-links")
        refs.get_by_role("button").filter(has_text="PDF 2").click()
        check_page(page, 2)
        click(page, "回到补读")
        expect(panel.locator(".lesson-steps li")).to_have_count(5, timeout=30_000)
    shot("sound")
    panel.locator(".lesson-steps li").nth(2).scroll_into_view_if_needed()
    shot("steps")
    assert panel.evaluate(
        "e=> e.scrollWidth<=e.clientWidth && e.parentElement.scrollWidth<=e.parentElement.clientWidth"
    )
    click(panel, "印页 143 · PDF 155")
    check_page(page, 155)
    shot("reader")
    click(page, "回到补读")
    expect(page.locator(".lesson-steps li")).to_have_count(5, timeout=30_000)
    click(page, "返回 印页 89 · PDF 89")
    check_page(page, 89)
    return attempts[0]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--web", default="http://127.0.0.1:15476")
    args = parser.parse_args()
    require_lab()
    url = urlparse(args.web)
    assert args.web == f"http://127.0.0.1:{url.port}"
    if args.screenshots:
        args.screenshots.mkdir(mode=0o700, parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("ALAN_CHROMIUM", "/usr/bin/chromium"))
        try:
            for width in (1340, 390):
                page, account, errors = login(browser, args.web, args.data, width, "independent")

                def shot(label, page=page, width=width):
                    if args.screenshots:
                        page.screenshot(path=args.screenshots / f"lesson-{width}-{label}.png")

                lesson(page, account, shot)
                assert not errors, errors
                page.context.close()
                print(f"PASS lesson, replay, lost response, physical pages, return, width={width}")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
