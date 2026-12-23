"""Record only Chromium's synthetic microphone while actually turning PDF pages."""

import argparse
import hashlib
import json
import os
import re
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright
from productivity_boundary import logged_in
from productivity_browser import check_page, click, login
from productivity_fixture import require_lab


def capture(browser, data, web, student, width):
    key, asset = student["lesson"], student["files"]["slides"]
    path = "/workspace?asset=" + asset + "&course=" + student["course"] + "&page=13"
    page, _, errors = login(browser, web, data, width, "independent", path)
    page.context.grant_permissions(["microphone"], origin=web)
    check_page(page, 13)
    dialog = page.get_by_role("dialog", name="课堂录音")
    click(page, "课堂录音")
    dialog.get_by_label("关联课次").select_option(key)
    click(dialog, "开始")
    expect(dialog.locator(".calm-record-clock")).not_to_have_text("00:00")
    click(dialog, "收起")
    click(page, "这步没跟上")
    expect(page.locator(".desktop-notice").last).to_contain_text("疑点已保存在本机，将随录音一起上传。")
    pager = page.frame_locator('iframe[title="课件原页"]').locator("#page")
    pager.fill("14")
    pager.press("Enter")
    check_page(page, 14)
    click(page, "这步没跟上")
    page.locator(".calm-recording-live").click()
    submitted = []

    def lost_receipt(route):
        submitted.append(route.request.post_data_json)
        committed = route.fetch()
        assert committed.ok
        route.abort()

    endpoint = re.compile(r"/api/classroom/recordings/[0-9a-f-]{36}$")
    page.route(endpoint, lost_receipt, times=1)
    click(dialog, "结束")
    expect(dialog.get_by_role("alert")).to_be_visible()
    # Full reload exercises the persisted blob, mark ids, immutable revision and offsets.
    page.reload()
    click(page, "课堂录音")
    with page.expect_request(lambda r: r.method == "PUT" and endpoint.search(r.url)) as second:
        click(dialog, "关联并上传")
    expect(dialog.get_by_text("已上传", exact=True)).to_be_visible()
    assert submitted == [second.value.post_data_json] and not errors
    body = submitted[0]
    marks = body["marks"]
    assert body["lesson_id"] == key and [m["page"] for m in marks] == [13, 14]
    recording = marks[0]["recording_id"]
    assert second.value.url.endswith(recording)
    assert all(
        m["recording_id"] == recording and m["material_id"] == m["file_revision"] == asset for m in marks
    )
    assert len({m["mark_id"] for m in marks}) == 2
    with logged_in(data, student) as api:
        rows = api.get(f"classroom/lessons/{key}/marks").raise_for_status().json()
        current = [r for r in rows if r["recording_id"] == recording]
        assert len(current) == 2
        for saved in current:
            assert any(all(saved[k] == v for k, v in m.items()) for m in marks)
            assert saved["audio"] is None
        wav = api.get(f"classroom/recordings/{recording}/audio").raise_for_status().content
    assert wav[:4] == b"RIFF" and hashlib.sha256(wav).hexdigest() == body["sha256"]
    assert 0 < marks[0]["offset_ms"] <= marks[1]["offset_ms"] <= (len(wav) - 44) / 32
    page.context.close()
    print("PASS synthetic microphone", width, "px, pages 13/14, lost receipt, reload, two taps and same WAV")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--web", default="http://127.0.0.1:15476")
    args = parser.parse_args()
    require_lab()
    assert args.web == f"http://127.0.0.1:{urlparse(args.web).port}"
    student = json.loads((args.data / "students.json").read_text())["independent"]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=os.getenv("ALAN_CHROMIUM", "/usr/bin/chromium"),
            args=["--use-fake-device-for-media-stream"],
        )
        try:
            for width in (1340, 390):
                capture(browser, args.data, args.web, student, width)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
