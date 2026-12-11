"""Reopen a late student's two real commitments after an explicitly confirmed move."""
import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path
import runpy
from uuid import NAMESPACE_URL, uuid5

common = runpy.run_path(str(Path(__file__).with_name("check-planning-day.py")))
read, save, login, request, collect = (common[k] for k in ("read", "save", "login", "request", "collect"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--credentials", type=Path, required=True, help="Use a dedicated student; this test sets their time zone.")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    out = args.out.resolve()
    if ".local" not in out.parts or not out.name.startswith("SJ-C-"):
        raise ValueError("Use a private SJ-C- directory")
    out.mkdir(parents=True, exist_ok=True)
    case_file = out / "case.json"
    if not case_file.exists():
        utc = datetime.now(timezone.utc)
        offset = next(hours for hours in range(-12, 15) if (utc.hour + hours) % 24 == 22)
        zone = "Etc/GMT" + (f"{-offset:+d}" if offset else "")
        now = utc.astimezone(timezone(timedelta(hours=offset)))
        due = (now + timedelta(days=1)).replace(hour=14, minute=0, second=0, microsecond=0)
        old = (now + timedelta(minutes=5)).replace(second=0, microsecond=0)
        save(case_file, {"now":now.isoformat(), "zone":zone, "budget":8, "old":old.isoformat(), "new":due.isoformat(),
            "oracle":"Eight minutes to turn in work due at 08:00; move exactly the 2-chapter review, keep same task ID, on-time deadline and all other reminders."})
    case = read(case_file)
    now, old, due = (datetime.fromisoformat(case[k]) for k in ("now", "old", "new"))
    zone = case["zone"]
    pair = read(args.credentials)
    cid = str(uuid5(NAMESPACE_URL, out.name + "/late"))
    review, urgent = out.name + " 余下两章", out.name + " 明早作业"
    with login(pair["origin"], pair["accounts"][0]) as c:
        prefs = request(c, "GET", "/api/advice/settings")
        request(c, "PUT", "/api/advice/settings", json={**prefs, "timezone":zone})
        before = request(c, "GET", "/api/advice/goals")
        def goal(title, when, deadline):
            previous = next((g for g in before if g["title"] == title), None)
            return previous or request(c, "POST", "/api/advice/goals", json={"title":title, "remind_at":int(when.timestamp()), "due_label":deadline})
        work = goal(review, old, "后天")
        task = goal(urgent, old + timedelta(minutes=5), "明早08:00")
        if c.get("/api/agent/conversations/" + cid).status_code == 404:
            request(c, "POST", "/api/agent/conversations", json={"id":cid, "title":out.name})
        before = request(c, "GET", "/api/advice/goals")
        collect(c, out, cid, "triage",
            f"现在已经{now:%H:%M}，本来说学完三章，结果刚看完第一章。刚刚才通知：明早8点要交的作业已经写好，但还没上传。"
            f"我想八分钟后熄灯。明天下午两点到两点四十确定可用，剩下两章后天到期。帮我收尾，先别改跟进。")
        after_proposal = request(c, "GET", "/api/advice/goals")
        collect(c, out, cid, "confirmed",
            f"我确认。把跟进里「{review}」的原提醒（{old.isoformat(timespec='minutes')}）改到我所在时区的明天下午14:00，"
            "仍是一条记录。先不碰其他待办和截止时间。")
    with login(pair["origin"], pair["accounts"][0]) as c:
        after = request(c, "GET", "/api/advice/goals")
    target = next(g for g in after if g["id"] == work["id"])
    checks = {"proposal_kept_tasks": before == after_proposal,
        "manual_tasks_have_no_unrequested_steps": task["steps"] == work["steps"] == [],
        "reopen_one_same_task_moved": target["remind_at"] == int(due.timestamp()) and target["due_label"] == work["due_label"]
            and sum(g["title"] == review for g in after) == 1,
        "new_urgent_unchanged": task in after,
        "other_tasks_unchanged": [g for g in after if g["id"] != work["id"]] == [g for g in before if g["id"] != work["id"]]}
    save(out / "state.json", {"before":before, "proposal":after_proposal, "reopened":after, "checks":checks})
    print(checks)
    if not all(checks.values()):
        raise SystemExit("Review replan evidence")


if __name__ == "__main__":
    main()
