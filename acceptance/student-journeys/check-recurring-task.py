"""Observe a weekly task in another timezone, including editing from an older client."""
from argparse import ArgumentParser
from datetime import datetime, timedelta, timezone
import time
from uuid import uuid4

from journey_client import api, conversation, output_directory, save, session


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    parser.add_argument("--baseline", action="store_true")
    args = parser.parse_args()
    directory = output_directory(args.run_id)
    receipt = {"checks": [], "operations": []}

    def check(name, passed):
        receipt["checks"].append({"name": name, "passed": bool(passed)})
        save(directory / "result.json", receipt)
        assert passed, name

    def parsed(iso):
        return datetime.fromisoformat(iso.replace("Z", "+00:00"))

    with session(account_index=1) as client:
        cid = conversation(client, directory, "weekly")
        key = str(uuid4())
        path = "agent/schedules"

        def submit(method, route, body):
            r = api(client, method, route, json=body)
            deadline = time.monotonic() + 90
            while r["state"] in {"running", "queued", "recovering"} and time.monotonic() < deadline:
                time.sleep(.5)
                r = api(client, "GET", "agent/runs/" + r["id"])
            receipt["operations"].append({"state": r["state"], "id": r["id"], "error": r.get("error")})
            save(directory / "result.json", receipt)
            assert r["state"] == "completed", r.get("error")

        def action(verb):
            submit("POST", f"{path}/{key}/action", {"id": str(uuid4()), "conversation_id": cid, "action": verb})

        def read():
            return next(row for row in api(client, "GET", path) if row["id"] == key)

        first = (datetime.now(timezone.utc) + timedelta(minutes=5)).replace(microsecond=0)
        body = {"id": key, "conversation_id": cid, "title": "周复习清单", "text": "只回复一句：复查本周的一处单位换算。",
                "run_at": first.isoformat(), "timezone": "America/New_York", "repeat_every_days": 7}
        if args.baseline:
            r = client.post("/api/" + path, json=body)
            receipt["status"] = r.status_code
            receipt["detail"] = r.json().get("detail")
            check("periodic request rejected before change", r.status_code == 422)
            return
        submit("POST", path, body)
        try:
            check("native recurrence round trip", read()["schedule"]["repeat_every_days"] == 7)
            action("pause")
            updated = (datetime.now(timezone.utc) + timedelta(seconds=50)).replace(microsecond=0)
            # An installed older app will send only the original scheduling fields.
            edit = {**body, "id": str(uuid4()), "run_at": updated.isoformat(), "title": "每周复查单位"}
            del edit["repeat_every_days"]
            submit("PUT", path + "/" + key, edit)
            row = read()
            check("legacy edit retained paused state and period", not row["enabled"] and row["schedule"]["repeat_every_days"] == 7)
            check("timezone preserved same scheduled instant",
                  row["schedule"]["timezone"] == "America/New_York" and parsed(row["schedule"]["run_at"]) == updated)
            action("resume")
            deadline = time.monotonic() + 180
            while time.monotonic() < deadline:
                history = api(client, "GET", f"{path}/{key}/history")
                if any(item.get("status") in {"success", "error", "cancelled"} for item in history):
                    break
                time.sleep(1)
            receipt["history"] = history
            check("one real scheduled execution", len(history) == 1 and history[0]["status"] == "success" and history[0]["trigger"] == "scheduled")
            row = read()
            receipt["next"] = row["state"].get("next_run_at")
            check("next instance seven days later", bool(receipt["next"]) and parsed(receipt["next"]) == updated + timedelta(days=7))
            submit("PUT", path + "/" + key, {**edit, "id": str(uuid4()), "repeat_every_days": None,
                                             "run_at": first.isoformat()})
            check("explicit change back to one time", not read()["schedule"].get("repeat_every_days"))
        finally:
            action("delete")
            check("cleanup removed only this job", all(row["id"] != key for row in api(client, "GET", path)))


if __name__ == "__main__":
    main()
