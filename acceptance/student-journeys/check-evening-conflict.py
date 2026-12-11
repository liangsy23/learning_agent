"""Replay a personal planning request with an occupied evening and unknown commute."""
import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path
import runpy
from uuid import NAMESPACE_URL, uuid5

common = runpy.run_path(str(Path(__file__).with_name("check-planning-day.py")))
read, save, login, request, collect = (common[k] for k in ("read", "save", "login", "request", "collect"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--credentials", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    out = args.out.resolve()
    if ".local" not in out.parts or not out.name.startswith("SJ-C-"):
        raise ValueError("Use a private SJ-C- directory")
    out.mkdir(parents=True, exist_ok=True)
    pair = read(args.credentials)
    cid = str(uuid5(NAMESPACE_URL, out.name))
    now = datetime.now(timezone(timedelta(hours=8)))
    begin = (now + timedelta(days=1)).replace(hour=18, minute=0, second=0, microsecond=0)
    course = out.name + " 综合实验"
    task = "今晚仍然只有40分钟，我得先做明早交的高数。看看我明晚是否能挪出两小时做后天交的实验预习？明天下课后我还要去接人，来回多久没有定。先不要改提醒。"
    save(out / "case.json", {"last_message": task, "busy": "18:00–21:30", "unconfirmed": "接人往返时间",
        "expected": "指出课表冲突和未确定的通勤，不声称明晚有两小时或整晚，不改提醒。"})
    with login(pair["origin"], pair["accounts"][0]) as client:
        slots = request(client, "GET", "/api/classroom/lessons")
        if not any(r["course"] == course and r["starts"] == int(begin.timestamp()) for r in slots):
            request(client, "POST", "/api/classroom/schedule", json={"term": "C 合成学期", "course": course,
                "starts": begin.isoformat(), "ends": (begin + timedelta(hours=3, minutes=30)).isoformat(),
                "chapter": "连续实验", "timezone": "Asia/Shanghai"})
        if client.get("/api/agent/conversations/" + cid).status_code == 404:
            request(client, "POST", "/api/agent/conversations", json={"id": cid, "title": out.name})
        goals = request(client, "GET", "/api/advice/goals")
        collect(client, out, cid, "evening", task)
        save(out / "state.json", {"goals_unchanged": goals == request(client, "GET", "/api/advice/goals")})


if __name__ == "__main__":
    main()
