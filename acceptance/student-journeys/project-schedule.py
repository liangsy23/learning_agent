"""S12: edit, pause, resume and cancel a real native schedule after S11's supply correction."""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import time
from uuid import uuid4

import httpx


def new_id():
    return str(uuid4())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--research", required=True, type=Path)
    parser.add_argument("--credentials", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    origin = json.loads(args.credentials.read_text(encoding="utf-8"))
    if origin["origin"].rstrip("/") != "http://127.0.0.1:18012":
        raise SystemExit("This test requires the isolated project-week QA.")
    product = json.loads(args.research.read_text(encoding="utf-8"))["alan"]
    cid, job, cancelled = product["conversation"], new_id(), new_id()
    target = "acceptance/project-schedule-" + job + ".txt"
    args.out.mkdir(parents=True, exist_ok=True)
    artifact = args.out / ("schedule-" + job + ".json")
    report = {"conversation": cid, "job": job, "cancelled_job": cancelled, "target": target, "checks": [], "operations": []}

    def save():
        artifact.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    def check(label, value):
        report["checks"].append({"name": label, "passed": bool(value), "utc": datetime.now(timezone.utc).isoformat()})
        save()
        if not value:
            raise AssertionError(label)

    def wait_until(date):
        while (delay := (date - datetime.now(timezone.utc)).total_seconds()) > 0:
            time.sleep(min(1, delay))

    with httpx.Client(base_url=origin["origin"], trust_env=False, headers={"X-Learning-Client":"1"}, timeout=20) as app, \
            httpx.Client(base_url="http://127.0.0.1:18903", trust_env=False, headers={"X-Agent-Id": "default"}, timeout=20) as native:
        def submit(method, route, body):
            request = app.request(method, route, json=body).raise_for_status().json()
            for _ in range(200):
                run = app.get("/api/agent/runs/" + request["id"]).raise_for_status().json()
                if run["state"] in {"completed", "cancelled", "interrupted", "failed"}:
                    break
                time.sleep(.25)
            report["operations"].append({"route": route, "id": request["id"], "state": run["state"]})
            check("operation_" + request["id"], run["state"] == "completed")
            return request

        def action(job_id, verb):
            return submit("POST", "/api/agent/schedules/" + job_id + "/action", {"id": new_id(), "conversation_id": cid, "action": verb})

        def result_bytes(path):
            return native.get("/api/workspace/file-download", params={"root": "workspace", "path": path})

        def history():
            return app.get("/api/agent/schedules/" + job + "/history").raise_for_status().json()

        app.post("/api/login", json=origin["accounts"][0]).raise_for_status()
        now = datetime.now(timezone.utc)
        old_time, new_time = now + timedelta(seconds=40), now + timedelta(seconds=90)
        job_body = {"id": job, "conversation_id": cid, "title": "准备项目实验选型结果", "timezone": "UTC",
                    "run_at": old_time.isoformat(), "text": f"请从本会话最新的修订报告读取电源更正和最终可选型号。只写工作区 {target}，"
                    "一行写选定的型号、供电电压和典型静态功耗（要带单位），无需说明；不做其他文件或提醒。"}
        report.update(old_time=old_time.isoformat(), new_time=new_time.isoformat())
        try:
            create = submit("POST", "/api/agent/schedules", job_body)
            again = app.post("/api/agent/schedules", json=job_body).raise_for_status().json()
            check("duplicate_submit_one_operation", create["id"] == again["id"])
            submit("PUT", "/api/agent/schedules/" + job, {**job_body, "id": new_id(), "run_at": new_time.isoformat()})
            action(job, "pause")
            second_path = target.replace(".txt", "-cancelled.txt")
            submit("POST", "/api/agent/schedules", {**job_body, "id": cancelled, "text": job_body["text"].replace(target, second_path)})
            action(cancelled, "pause")
            action(cancelled, "delete")
            check("file_absent_before_trigger", result_bytes(target).status_code == 404)
            wait_until(old_time + timedelta(seconds=2))
            check("old_time_and_paused_no_run", not history() and result_bytes(target).status_code == 404)
            check("cancelled_no_side_effect", result_bytes(second_path).status_code == 404)
            action(job, "resume")
            wait_until(new_time)
            for _ in range(240):
                actual = history()
                if actual and actual[0]["status"] in {"success", "error", "cancelled"}:
                    break
                time.sleep(.5)
            report["history"] = actual
            check("one_native_scheduled_execution", len(actual) == 1 and actual[0]["status"] == "success" and actual[0]["trigger"] == "scheduled")
            output = result_bytes(target).raise_for_status().text.strip()
            report["output"] = output
            check("file_uses_corrected_project_condition", "B22" in output and "A17" not in output and
                  re.search(r"5(?:[.]0+)?\s*V", output, re.I) and re.search(r"2(?:[.]0+)?\s*mW", output, re.I))
            for _ in range(45):
                convo = app.get("/api/agent/conversations/" + cid).raise_for_status().json()
                saved = [m for m in convo["messages"] if m["data"].get("kind") == "scheduled_result" and m["data"].get("schedule_id") == job]
                if saved and saved[0]["data"].get("files"):
                    break
                time.sleep(.5)
            check("one_result_visible", len(saved) == 1 and len(saved[0]["data"].get("files", [])) == 1)
            file = saved[0]["data"]["files"][0]
            after_reopen = app.get("/api/files/" + file["id"]).raise_for_status().text.strip()
            check("visible_file_is_exact_native_output", after_reopen == output)
            report["status"] = "passed"
        except Exception as error:
            report["status"], report["error"] = "failed", str(error)
            raise
        finally:
            save()
            print(json.dumps({"status": report["status"], "path": str(artifact), "output": report.get("output")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
