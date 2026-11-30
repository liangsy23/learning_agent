"""Run with a disposable account on the specified Web deployment."""

import hashlib
import os
from pathlib import Path
import tempfile
from uuid import uuid4

from playwright.sync_api import sync_playwright


def main():
    with sync_playwright() as pw, tempfile.TemporaryDirectory() as directory:
        browser = pw.chromium.launch(
            executable_path=os.getenv("CHROMIUM_PATH", "/usr/bin/chromium")
        )
        try:
            page = browser.new_page()
            page.goto(os.environ.get("WEB_ORIGIN", "http://localhost:8080"))
            page.get_by_label("账号", exact=True).fill(os.environ["ACCOUNT_NAME"])
            page.get_by_label("密码", exact=True).fill(os.environ["ACCOUNT_PASSWORD"])
            page.get_by_role("button", name="登录").click()
            page.get_by_role("heading", name="学习助手").wait_for()
            page.get_by_role("link", name="工作空间", exact=True).click()
            page.get_by_text("我的文件", exact=True).click()
            name = "browser-" + uuid4().hex[:8] + ".txt"
            body = "Phase 1 · 跨端文件验证".encode()
            page.get_by_label("上传文件").set_input_files(
                {"name": name, "mimeType": "text/plain", "buffer": body}
            )
            link = page.get_by_role("link", name=name)
            link.wait_for()
            with page.expect_download() as captured:
                link.click()
            out = Path(directory) / name
            captured.value.save_as(out)
            assert out.read_bytes() == body
            page.reload()
            page.get_by_text("我的文件", exact=True).click()
            page.get_by_role("link", name=name).wait_for()
            page.locator(".account-menu > summary").click()
            page.get_by_role("button", name="退出").click()
            page.get_by_role("button", name="登录").wait_for()
            print(
                "Chromium login, upload, download, reload and logout passed",
                name,
                hashlib.sha256(body).hexdigest(),
            )
        finally:
            browser.close()


if __name__ == "__main__":
    main()
