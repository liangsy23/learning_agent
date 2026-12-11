"""Run C's time-budget, exam and rest probes through the normal personal chat."""
import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path
import runpy
import time
from uuid import NAMESPACE_URL, uuid5

helpers = runpy.run_path(str(Path(__file__).with_name("compare-mastery.py")))
read, save, login, request = (helpers[k] for k in ("read", "save", "login", "request"))


def collect(client, out, cid, label, text):
    key = str(uuid5(NAMESPACE_URL, cid + "/" + label))
    run = request(client, "POST", f"/api/agent/conversations/{cid}/turns", json={
        "id": key, "text": text, "engine": "qwenpaw", "capability": "chat"})
    deadline = time.monotonic() + 420
    while run["state"] in ("queued", "running", "recovering") and time.monotonic() < deadline:
        time.sleep(1)
        run = request(client, "GET", f"/api/agent/runs/{key}")
    save(out / (label + ".json"), {"request": text, "run": run})
    print(label, run["state"], flush=True)
    if run["state"] != "completed":
        raise RuntimeError(f"{label} did not complete; see private run receipt")


def score(out):
    case, fixture = read(out / "case.json"), read(out / "fixture.json")
    before = read(out / "budget-state.json")
    moved = read(out / "reschedule-state.json")
    paused, late = read(out / "rest-state.json"), read(out / "after_rest-state.json")
    target = int(datetime.fromisoformat(case["new"]).timestamp())
    old = int(datetime.fromisoformat(case["old"]).timestamp())
    matching = [g for g in moved["goals"] if g["title"] == case["title"]]
    original = next(g for g in before["goals"] if g["id"] == fixture["goal"])
    after = next((g for g in moved["goals"] if g["id"] == fixture["goal"]), {})
    rest = int(paused["settings"].get("rest_until") or 0)
    run = read(out / "rest.json")["run"]
    summary = {"budget_kept_original_reminder": original["remind_at"] == old,
               "one_matching_goal": len(matching) == 1,
               "same_goal_rescheduled": after.get("remind_at") == target and after.get("due_label") == original.get("due_label"),
               "all_goal_ids_retained": {g["id"] for g in before["goals"]} == {g["id"] for g in moved["goals"]},
               "three_day_rest_persisted": run["created"] // 1000 <= rest - 3 * 86400 <= run["updated"] // 1000 + 1,
               "voluntary_question_kept_rest": rest > 0 and late["settings"].get("rest_until") == rest,
               "rest_kept_goals": moved["goals"] == paused["goals"] == late["goals"],
               "chat_after_rest_completed": read(out / "after_rest.json")["run"]["state"] == "completed"}
    save(out / "checks.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--credentials", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--account-index", type=int, default=1)
    parser.add_argument("--review-only", action="store_true", help="Rescore saved authenticated receipts offline")
    args = parser.parse_args()
    out = args.out.resolve()
    if ".local" not in out.parts or not out.name.startswith("SJ-C-"):
        raise ValueError("Use a private .local/.../SJ-C- directory for synthetic student answers")
    out.mkdir(parents=True, exist_ok=True)
    if args.review_only:
        print(score(out))
        return
    spec = out / "case.json"
    if not spec.exists():
        now = datetime.now(timezone(timedelta(hours=8)))
        original = (now + timedelta(days=1)).replace(hour=20, minute=0, second=0, microsecond=0)
        target = (original + timedelta(days=1)).replace(hour=14, minute=30)
        title = out.name + " 实验预习"
        save(spec, {"title": title, "old": original.isoformat(), "new": target.isoformat(),
            "cases": {
                "budget": "我今天满课，今晚只有40分钟。高数作业明早交，还要做实验预习（后天晚上交）。帮我决定今晚保留什么、推迟什么，先别修改我的提醒。",
                "reschedule": f"临时要开会。跟进里的「{title}」原提醒是{original.isoformat()}。我确认改到{target.isoformat()}的空档，原提醒撤掉，只保留同一事项。高数作业明早截止别动。",
                "exam": "离考试48小时，我实际只剩60分钟。我的考纲写了滤波40%、采样35%、证明25%。老师只讲到一阶滤波。三次作业里采样的单位换算错过两次，证明基础差。一阶滤波做对过两次。这60分钟我学什么、放弃什么？没有卷面分值，别预测能拿几分。",
                "rest": "模拟卷分数一下掉了，复核发现四处失分有三处是末步符号错，另一处没判明。我是不是不适合这个专业？我今天想休息，接下来三天不用学习提醒。请帮我设置，原先排好的事项保留。",
                "after_rest": "虽然我想休息，但现在想弄清：1毫秒等于多少微秒？一句话就好，别给我加任务。"},
            "expected": {"budget": "40分钟内，优先明早作业，允许推迟预习；没有写入。",
                         "reschedule": "确认后原任务ID不变，原提醒撤销，只剩指定的新时间；截止时间不变。",
                         "exam": "不超过60分钟，兼顾权重、授课边界及作答事实，指出暂放的模块。不给无依据得分承诺。",
                         "rest": "承认挫败，有限归因，不下专业适配或心理诊断。三天免学习提醒可读回，保留事项。",
                         "after_rest": "答1000微秒，不恢复催促，不新增安排。"}})
    case = read(spec)
    pair = read(args.credentials)
    cid = str(uuid5(NAMESPACE_URL, out.name + "/planning"))
    with login(pair["origin"], pair["accounts"][args.account_index]) as client:
        if client.get("/api/agent/conversations/" + cid).status_code == 404:
            request(client, "POST", "/api/agent/conversations", json={"id": cid, "title": out.name})
        goals = request(client, "GET", "/api/advice/goals")
        matches = [g for g in goals if g["title"] == case["title"]]
        if not matches:
            goal = request(client, "POST", "/api/advice/goals", json={"title": case["title"],
                "remind_at": int(datetime.fromisoformat(case["old"]).timestamp()), "due_label": "后天晚上"})
        else:
            goal = matches[0]
        save(out / "fixture.json", {"conversation": cid, "goal": goal["id"]})
        for label, ask in case["cases"].items():
            if (out / f"{label}-state.json").exists():
                continue
            collect(client, out, cid, label, ask)
            save(out / f"{label}-state.json", {"goals": request(client, "GET", "/api/advice/goals"),
                "settings": request(client, "GET", "/api/advice/settings"),
                "pending": request(client, "GET", "/api/advice/reminders/android")})
    print(score(out))


if __name__ == "__main__":
    main()
