"""Advance the dedicated QA teaching clock and capture each student's actual day.

Run from the repository root. Use --action observe to look without intervening,
start to open a due recommendation, submit to send the student's own answer,
and chat or question for a new conversation turn. No action alters host time.
"""
import argparse
from datetime import date, datetime, time as wall_time, timedelta, timezone
import json
from pathlib import Path
import runpy
import time
from uuid import NAMESPACE_URL, uuid5


shared = runpy.run_path(str(Path(__file__).with_name("compare-mastery.py")))
read, save, login, request, turn, products = (shared[key] for key in ("read", "save", "login", "request", "turn", "products"))


def wait_for(client, key):
    deadline = time.monotonic() + 480
    while time.monotonic() < deadline:
        result = request(client, "GET", "/api/agent/runs/" + key)
        if result["state"] not in {"queued", "running", "recovering"}:
            return result
        time.sleep(1)
    raise TimeoutError("Run did not reach a terminal state")


def observe(client, conversation_id):
    paths = {"recommendations": "/api/advice/recommendations", "history": "/api/advice/recommendations?history=true",
             "goals": "/api/advice/goals", "inbox": "/api/advice/inbox", "agent_jobs": "/api/agent/schedules"}
    snapshot = {name: request(client, "GET", path) for name, path in paths.items()}
    detail = request(client, "GET", "/api/agent/conversations/" + conversation_id)
    snapshot["diagnostic_chat_message_ids"] = [m["id"] for m in detail["messages"]]
    return snapshot


def run(args):
    private = (Path.cwd() / ".local").resolve()
    if any(not p.resolve().is_relative_to(private) for p in (args.lab, args.source, args.out)):
        raise ValueError("Private inputs and receipts belong under the local QA directory")
    actor = read(args.lab / "student-private.json")
    if actor["origin"] != "http://127.0.0.1:18012":
        raise ValueError("This driver is for the dedicated week lab at port 18012")
    if args.action == "seed":
        if args.day != 1 or not args.first_day:
            raise ValueError("Set --first-day for the initial D1 seed")
        timezone_check = datetime.combine(args.first_day, wall_time(8), tzinfo=timezone(timedelta(hours=8)))
    else:
        original = read(args.source / "anchors.json")
        timezone_check = datetime.fromisoformat(original["first_class"])
    now = datetime.combine(timezone_check.date() + timedelta(days=args.day - 1),
                           datetime.strptime(args.at, "%H:%M").time(), tzinfo=timezone_check.tzinfo)
    instant = int(now.timestamp())
    clock = args.lab / "clock/now"
    if instant < int(clock.read_text(encoding="ascii")):
        raise ValueError("Use a later step or a fresh lab for a separate run")
    temp = clock.with_suffix(".new")
    temp.write_text(str(instant), encoding="ascii")
    temp.replace(clock)
    if args.action == "seed":
        with login(actor["origin"], actor["account"]) as c:
            shared["prepare_source"](c, args.source, first_day=timezone_check, second_lesson_offset=2)
        print("Captured the student's two classes, source material, native question and wrong answer")
        return
    args.out.mkdir(parents=True, exist_ok=True)
    anchors_path = args.out / "anchors.json"
    anchors = read(anchors_path) if anchors_path.exists() else {"origin": original["conversation"]}
    if anchors["origin"] != original["conversation"]:
        raise ValueError("A week ledger is tied to a single source student")
    stage = args.out / f"D{args.day}-{args.at.replace(':','')}-{args.action}"
    stage.mkdir(exist_ok=True)
    src = {"course_id": original["course"], "asset_id": original["material"], "page": 1}
    with login(actor["origin"], actor["account"]) as c:
        if request(c, "GET", "/api/me")["id"] != original["seed_owner"]:
            raise AssertionError("Week student does not own this source")
        baseline = observe(c, original["conversation"])
        if not (stage / "before.json").exists():
            save(stage / "before.json", baseline)
        if args.action == "start":
            candidates = [r for r in baseline["recommendations"] if r["course"].startswith(args.source.name + "-")]
            if len(candidates) != 1:
                raise AssertionError("Expected one visible RC review")
            rec = candidates[0]
            begin = request(c, "POST", "/api/advice/recommendations/" + rec["id"] + "/start")
            save(stage / "start.json", begin)
            run_result = wait_for(c, begin["run_id"])
            save(stage / "run.json", run_result)
            if run_result["state"] != "completed":
                raise AssertionError("Native variant did not complete")
            doc = request(c, "GET", "/api/agent/conversations/" + begin["conversation_id"])
            cards = products(doc, "mastery_question", begin["run_id"])
            if len(cards) != 1:
                raise AssertionError("Expected one native variant")
            anchors["active"] = {"conversation": begin["conversation_id"], "card": cards[0]["question_id"]}
            save(anchors_path, anchors)
            save(stage / "card.json", cards[0])
            print(cards[0]["prompt"])
        if args.action in {"question", "chat", "submit"}:
            text = args.text or (args.input.read_text(encoding="utf-8") if args.input else "")
            if not text.strip():
                raise ValueError("Supply the student's actual text")
            if args.action == "submit":
                active = anchors["active"]
                cid = active["conversation"]
                final = turn(c, stage, cid, "answer", text, src, active["card"])
                rid = read(stage / "answer-run.json")["id"]
                grades = products(final, "mastery_grade", rid)
                save(stage / "grading.json", {"grades": grades, "following_cards": products(final, "mastery_question", rid)})
                print(json.dumps([{k: grade.get(k) for k in ("result", "is_correct", "independent", "feedback")}
                                  for grade in grades], ensure_ascii=False))
            else:
                cid = str(uuid5(NAMESPACE_URL, original["conversation"] + "/" + args.thread))
                if c.get("/api/agent/conversations/" + cid).status_code == 404:
                    request(c, "POST", "/api/agent/conversations", json={"id": cid, "title": args.thread})
                label = stage.name
                if args.action == "question":
                    result = turn(c, stage, cid, label, text, src)
                    rid = read(stage / (label + "-run.json"))["id"]
                    cards = products(result, "mastery_question", rid)
                    if len(cards) != 1:
                        raise AssertionError("Expected an independent held-out card")
                    anchors["active"] = {"conversation": cid, "card": cards[0]["question_id"]}
                    save(anchors_path, anchors)
                    save(stage / "card.json", cards[0])
                    print(cards[0]["prompt"])
                else:
                    rid = str(uuid5(NAMESPACE_URL, cid + "/" + label))
                    sent = {"id": rid, "engine": "qwenpaw", "capability": "chat", "text": text, "source": src}
                    request(c, "POST", "/api/agent/conversations/" + cid + "/turns", json=sent)
                    result = wait_for(c, rid)
                    save(stage / "run.json", result)
                    save(stage / "conversation.json", request(c, "GET", "/api/agent/conversations/" + cid))
                    print(json.dumps({"state": result["state"], "answer": result.get("answer","")[:1800]}, ensure_ascii=False))
        after = observe(c, original["conversation"])
        save(stage / "after.json", after)
        save(stage / "step.json", {"teaching_clock": now.isoformat(), "day": args.day, "action": args.action,
                                   "optional_count": len(after["recommendations"]), "reviewed_count": len(after["history"]),
                                   "goal_count": len(after["goals"]), "inbox_count": len(after["inbox"])})
        save(anchors_path, anchors)
        print(stage.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("lab", "source", "out"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--day", type=int, choices=range(1, 8), required=True)
    parser.add_argument("--at", default="12:00")
    parser.add_argument("--action", choices=("seed", "observe", "start", "submit", "question", "chat"), required=True)
    parser.add_argument("--first-day", type=date.fromisoformat, help="local D1 calendar date for the initial seed")
    parser.add_argument("--thread", default="一周学习对话")
    parser.add_argument("--text")
    parser.add_argument("--input", type=Path)
    run(parser.parse_args())
