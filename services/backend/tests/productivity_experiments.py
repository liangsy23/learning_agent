"""Real browser to backend, numerical verification, evidence, and deliberate lost receipt."""

import argparse
import os
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright
from productivity_boundary import demo_services, logged_in, turn
from productivity_browser import click, login
from productivity_fixture import require_lab
from sqlalchemy import select

from learning import experiment_worker
from learning.db import sessions
from learning.experiment_schema import attempts

PROFILES = [
    ("independent", "impedance", 1340, "这道题已经做完，我想自己验证串联电抗是不是就能匹配。"),
    ("helped", "echo", 390, "我想探索用脉冲时差判断同轴线的断点位置。"),
]


def seed(api, user, template, text):
    api.put("advice/settings", json={"quiet_from": 0, "quiet_to": 0}).raise_for_status()
    _, reply = turn(api, user, text)
    pending = reply["data"]["opportunity"]
    assert pending["state"] == "pending"
    assert experiment_worker.run_once(pending["opportunity_id"])
    item = api.get("agent/opportunities/" + pending["opportunity_id"]).raise_for_status().json()
    assert item["template"] == template and item["state"] == "offered"
    return item


def resume(api, template):
    current = api.post("agent/current", json={}).raise_for_status().json()
    item = current["messages"][-1]["data"]["opportunity"]
    assert item["template"] == template
    return api.get("agent/opportunities/" + item["opportunity_id"]).raise_for_status().json()


def slide(panel, name, n):
    slider = panel.get_by_role("slider", name=name, exact=True)
    slider.evaluate(
        """(element,n)=>{
        const set=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;
        set.call(element,String(n)); element.dispatchEvent(new Event('input',{bubbles:true}))
        }""",
        n,
    )
    expect(slider).to_have_value(str(n))


def verify(page, api, snapshot, shot):
    key = snapshot["opportunity_id"]
    template = snapshot["template"]
    panel = page.locator(".chat-log .lab-card").last
    expect(panel).to_be_visible(timeout=30000)

    def state():
        return api.get("agent/opportunities/" + key).raise_for_status().json()

    original = snapshot["state"]
    if original == "offered":
        expect(panel.locator(".lab-plot,.lab-wave")).to_have_count(0)
        panel.locator("summary").first.click()
        expect(panel).to_contain_text(snapshot["basis"])
        shot("offer")
        click(panel, "稍后")
        expect(panel.get_by_role("button", name="稍后")).to_have_count(0)
    if original in ("offered", "later"):
        click(panel, "试一次")
    elif original != "done":
        click(panel, "继续验证")
    if original in ("offered", "later", "predict"):
        if template == "impedance":
            click(panel, "负电抗")
            click(panel, "仍不匹配")
        else:
            panel.get_by_label("断点距端口多少米？").fill("101")
        shot("prediction")
        click(panel, "记录预测并验证")
        expect(panel).to_contain_text("模拟验证")
    if original not in ("transfer", "done"):
        if template == "impedance":
            for r in (30, 50):
                slide(panel, "电阻 R", r)
                slide(panel, "负载电抗 X", 40)
                slide(panel, "串联电抗 Xₛ", -40)
                with page.expect_response(
                    lambda r: r.url.endswith(key) and r.request.method == "POST"
                ) as response:
                    click(panel, "核对参数")
                assert response.value.ok
                expect(panel).to_contain_text("驻波比 1.667" if r == 30 else "补偿后 · 匹配")
                assert state()["observation"]["after"]["matched"] == (r == 50)
            shot("compensated")
        else:
            slide(panel, "断点位置", 120)
            if panel.get_by_role("button", name="移动断点").count():
                click(panel, "移动断点")
            expect(panel).to_contain_text("断点位于 120 m")
            wave = panel.locator(".lab-wave")
            bounds = wave.bounding_box()
            assert bounds["height"] > 85 and bounds["width"] > 235
            view = state()["observation"]
            for t in (0, view["delay_us"]):
                wave.click(position={"x": bounds["width"] * (t + 0.2) / 3.2, "y": 40})
            click(panel, "重算距离")
            expect(panel).to_contain_text("两处读数在峰顶附近")
            assert abs(state()["observation"]["estimate"] - 120) < 2
            panel.get_by_text("另看实测数据 · 课程 CSV").click()
            click(panel, "实测.csv")
            expect(panel).to_contain_text("有空白或缺测标记")
            expect(panel).to_contain_text("没有递增")
            panel.get_by_text("核对原始数据", exact=True).click()
            expect(panel.get_by_role("region", name="实验记录原表")).to_contain_text("0.7")
            shot("measurements")
        if not state()["kept"]:
            click(panel, "保留到跟进")
            expect(panel).to_contain_text("移出跟进")
        click(panel, "换一组条件独立判断")
    if original != "done":
        expect(panel).to_contain_text("换条件")
        expect(panel.locator(".lab-wave,.lab-plot")).to_have_count(0)
        trial = state()["trial"]
        if template == "impedance":
            click(panel, "正电抗" if trial["x"] < 0 else "负电抗")
            click(panel, "能匹配" if trial["r"] == 50 else "仍不匹配")
        else:
            panel.get_by_label("断点距端口多少米？").fill(str(trial["speed"] * trial["delay_us"] / 2e6))
            reason = (
                "缺少波速"
                if "速度未知" in trial["scenario"]
                else "没有往返时间"
                if "单频" in trial["scenario"]
                else "无法分辨回波"
            )
            click(panel, reason)
        panel.get_by_label("这次作答").select_option("none")
        panel.get_by_label("判断依据").fill("按新的已知量重新判断。")
        shot("trial")
        seen = []

        def once(route):
            if route.request.method != "POST":
                return route.continue_()
            seen.append(route.request.post_data_json["request_id"])
            if len(seen) == 1:
                result = route.fetch()
                assert result.ok
                return route.abort()
            route.continue_()

        page.route("**/opportunities/" + key, once)
        click(panel, "提交新判断")
        expect(panel.get_by_role("alert")).to_be_visible()
        click(panel, "提交新判断")
        expect(panel).to_contain_text("新条件判分")
        assert len(seen) == 2 and seen[0] == seen[1]
        assert all(r["correct"] for r in state()["evaluation"])
        shot("graded")
    page.reload()
    click(page.locator(".chat-log .lab-card").last, "回看验证结果")
    expect(panel).to_contain_text("新条件判分")
    assert state()["revisits"] > 0
    graph = panel.locator(".lab-plot svg,.lab-wave")
    graph.scroll_into_view_if_needed()
    box = graph.bounding_box()
    assert box["height"] > (155 if template == "impedance" else 85)
    assert panel.bounding_box()["width"] > (450 if template == "impedance" else 317)
    shot("revisited")
    page.get_by_role("button", name="跟进", exact=True).first.click()
    saved = page.locator(".lab-saved .lab-card").first
    expect(saved).to_contain_text(snapshot["title"])
    click(saved, "回看验证结果")
    expect(saved).to_contain_text("新条件判分")
    with sessions() as db:
        ops = db.scalars(select(attempts.c.kind).where(attempts.c.opportunity_id == key)).all()
        assert ops.count("predict") == ops.count("grade") == 1
        assert ops.count("revisit") >= 2


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--web", default="http://127.0.0.1:15476")
    parser.add_argument(
        "--resume", action="store_true", help="Reopen the most recent pair after interruption"
    )
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    require_lab()
    assert args.web == f"http://127.0.0.1:{urlparse(args.web).port}"
    if args.screenshots:
        args.screenshots.mkdir(mode=0o700, parents=True, exist_ok=True)
    with demo_services(args.data) as (accounts, _), sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("ALAN_CHROMIUM", "/usr/bin/chromium"))
        try:
            for profile, template, width, text in PROFILES:
                user = accounts[profile]
                with logged_in(args.data, user) as api:
                    snapshot = resume(api, template) if args.resume else seed(api, user, template, text)
                    if template == "echo" and not any(
                        f["name"] == "实测.csv" for f in api.get("files").raise_for_status().json()
                    ):
                        api.post(
                            "files",
                            params={"course_id": user["current"], "name": "实测.csv"},
                            content=b"time_us,volts\n0,1.00\n0.7,\n0.4,0.12\n1.0,0.4\n",
                        ).raise_for_status()
                    page, _, errors = login(browser, args.web, args.data, width, profile, route="/")

                    def shot(name, page=page, template=template):
                        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                        if args.screenshots:
                            page.screenshot(path=args.screenshots / f"practical-{template}-{name}.png")

                    try:
                        verify(page, api, snapshot, shot)
                        assert not errors, errors
                    except Exception:
                        if args.screenshots:
                            page.screenshot(path=args.screenshots / f"practical-{template}-failed.png")
                        raise
                    finally:
                        page.context.close()
                print(
                    f"{template} {width} {snapshot['state']}: controls, receipts and saved results passed",
                    flush=True,
                )
        finally:
            browser.close()


if __name__ == "__main__":
    main()
