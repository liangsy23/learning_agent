"""Replay A's material, school schedule and diagnostic with B's own upstreams.

Run from the repository root. Supply an existing A run or create one with
--prepare-a and a new SJ- directory. Supply a private QA
account-pair JSON (origin and accounts), and an output directory under .local.
Both actors must already have independent upstreams. The controller also verifies
two-way file and conversation isolation; this does not replace runtime isolation.
The same output directory resumes the same synthetic class and turns.
"""
import argparse
from contextlib import ExitStack, contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import time
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid5

import httpx


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, value):
    temporary = path.with_suffix(".part")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


@contextmanager
def login(origin, identity):
    parsed = urlsplit(origin)
    if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "::1", "localhost"}:
        raise ValueError("Use a loopback QA origin")
    with httpx.Client(base_url=origin, trust_env=False, follow_redirects=False, timeout=30,
                      headers={"X-Learning-Client": "1"}) as client:
        auth = client.post("/api/login", params={"mobile": True}, json=identity)
        auth.raise_for_status()
        client.headers["Authorization"] = "Bearer " + auth.json()["token"]
        try:
            yield client
        finally:
            client.post("/api/logout")


def request(client, method, path, **kwargs):
    result = client.request(method, path, **kwargs)
    result.raise_for_status()
    return result.json()


def snapshot(client, conversation, output):
    views = {}
    for key, path in (("goals", "/api/advice/goals"), ("schedules", "/api/agent/schedules"),
                      ("recommendations", "/api/advice/recommendations"),
                      ("inbox", "/api/advice/inbox")):
        response = client.get(path)
        views[key] = {"status": response.status_code}
        if response.is_success:
            items = response.json()
            views[key]["ids"] = sorted(str(item["id"]) for item in items)
            views[key]["conversation_matches"] = sum(item.get("conversation_id") == conversation for item in items)
    save(output, views)
    return views


def turn(client, directory, cid, label, question, source, card_id=None):
    key = str(uuid5(NAMESPACE_URL, cid + "/" + label))
    body = {"id": key, "text": question, "engine": "deeptutor", "capability": "mastery_path", "source": source}
    if card_id:
        body["mastery_answer"] = {"question_id": card_id, "text": question}
    save(directory / (label + "-request.json"), body)
    result = request(client, "POST", f"/api/agent/conversations/{cid}/turns", json=body)
    end = time.monotonic() + 480
    while result["state"] in {"queued", "running", "recovering"} and time.monotonic() < end:
        time.sleep(1)
        result = request(client, "GET", "/api/agent/runs/" + key)
    save(directory / (label + "-run.json"), result)
    if result["state"] != "completed":
        raise RuntimeError(f"{label}: {result['state']}")
    detail = request(client, "GET", "/api/agent/conversations/" + cid)
    save(directory / (label + "-conversation.json"), detail)
    return detail


def products(detail, key, run_id=None):
    return [p[key] for message in detail["messages"] if run_id is None or message.get("run_id") == run_id
            for p in message.get("data", {}).get("products", []) if key in p]


def matching_problem(card):
    # Native cards may use plain text or TeX unit commands such as 100\ \text{nF}.
    plain = re.sub(r"\\(?:text|mathrm)\{([^{}]+)\}", r"\1", card["prompt"].lower())
    prompt = re.sub(r"[\s\\$]", "", plain)
    return ("4.7" in prompt and ("100nf" in prompt or "100纳法" in prompt) and card.get("question_type") in {"short", "open"}
            and not card.get("options") and not re.search(r"(?:0[.]47ms|470[µμu]s)", prompt))


def prepare_source(client, directory, first_day=None, second_lesson_offset=1):
    """Capture an original wrong answer with the same UI-facing APIs as B."""
    if not directory.resolve().is_relative_to((Path.cwd() / ".local").resolve()) or not directory.name.startswith("SJ-"):
        raise ValueError("Prepare A in an ignored SJ- run directory")
    directory.mkdir(exist_ok=True, parents=True)
    checkpoint = directory / "anchors.json"
    if not checkpoint.exists() and any(directory.iterdir()):
        raise ValueError("Use a fresh SJ- directory or resume its own checkpoint")
    owner = request(client, "GET", "/api/me")["id"]
    if checkpoint.exists():
        ids = read(checkpoint)
        if ids.get("seed_owner") != owner:
            raise ValueError("This evidence directory belongs to another run")
    else:
        first = (first_day or datetime.now(timezone(timedelta(hours=8)))).replace(hour=8, minute=0, second=0, microsecond=0)
        ids = {"seed_owner": owner, "first_class": first.isoformat(), "run_id": directory.name, "runs": {}}
        for kind in ("conversation", "material"):
            ids[kind] = str(uuid5(NAMESPACE_URL, owner + "/" + directory.name + "/" + kind))
        save(checkpoint, ids)
    first = datetime.fromisoformat(ids["first_class"])
    name, term = directory.name + "-模拟电路", directory.name + "-学期"
    existing = request(client, "GET", "/api/classroom/lessons")
    for index, chapter in enumerate(("一阶 RC 单位换算", "一阶 RC 的时间响应")):
        starts = first + timedelta(days=index * second_lesson_offset)
        payload = {"term": term, "course": name, "starts": starts.isoformat(),
                   "ends": (starts + timedelta(minutes=45)).isoformat(), "chapter": chapter, "timezone": "Asia/Shanghai"}
        record = directory / f"schedule-{index+1}.json"
        if not any(l["course"] == name and l["term"] == term and l["starts"] == int(starts.timestamp()) for l in existing):
            result = request(client, "POST", "/api/classroom/schedule", json=payload)
            save(record, {"request": payload, "response": result})
        elif not record.exists():
            save(record, {"request": payload, "resumed_existing": True})
    lessons = sorted((l for l in request(client, "GET", "/api/classroom/lessons") if l["course"] == name and l["term"] == term),
                     key=lambda l: l["starts"])
    if len(lessons) != 2:
        raise AssertionError("expected two synthetic classes")
    save(directory / "lessons.json", lessons)
    ids.update(course=lessons[0]["course_id"], lessons=[l["id"] for l in lessons])
    raw = (f"{name} 课程练习材料\n第 1 页。模拟板 R1=4.7 kΩ，C1=100 nF；已知 τ=RC。\n"
           "请用 ms 作答，解释 nF、µF 的换算与 kΩ·µF 的量纲。").encode("utf-8")
    (directory / "synthetic-input.txt").write_bytes(raw)
    body = request(client, "POST", "/api/files", params={"upload_id": ids["material"], "course_id": ids["course"],
                   "lesson_id": ids["lessons"][0], "name": directory.name + "-RC.txt"}, content=raw,
                   headers={"Content-Type": "application/octet-stream"})
    if body["id"] != ids["material"] or client.get("/api/files/" + ids["material"]).content != raw:
        raise AssertionError("synthetic material readback")
    save(directory / "asset.json", body)
    cid = ids["conversation"]
    if client.get("/api/agent/conversations/" + cid).status_code == 404:
        request(client, "POST", "/api/agent/conversations", json={"id": cid, "title": directory.name + " RC 练习"})
    source = {"course_id": ids["course"], "asset_id": ids["material"], "page": 1}
    prompt = ("只用当前页的 R1、C1 参数，为我出一道一阶 RC 时间常数诊断题，求 τ，以毫秒作答并说明单位换算。"
              "必须发原生简答计算题卡，题干写出材料中的 R 和 C 的实际数值。我要自己解，先别给答案，也不要选择题。")
    detail = turn(client, directory, cid, "question", prompt, source)
    qrun = read(directory / "question-run.json")["id"]
    cards = [c for c in products(detail, "mastery_question", qrun) if matching_problem(c)]
    if not cards:
        raise AssertionError("native A card did not meet the fixed task; retain receipts for inspection")
    card = cards[-1]
    save(directory / "selected-card.json", card)
    answer = "我算出 4.7 ms，因为我把 100 nF 换成了 1 µF。"
    graded = turn(client, directory, cid, "wrong-answer", answer, source, card["question_id"])
    answer_id = read(directory / "wrong-answer-run.json")["id"]
    if not any(g.get("question_id") == card["question_id"] and g.get("is_correct") is False and g.get("final", True)
               for g in products(graded, "mastery_grade", answer_id)):
        raise AssertionError("native grade did not confirm a final wrong answer")
    ids.update(question_id=card["question_id"], runs={"question": qrun, "wrong-answer": answer_id})
    save(checkpoint, ids)


def run(args):
    out = args.out.resolve()
    if not out.is_relative_to((Path.cwd() / ".local").resolve()):
        raise ValueError("Keep private evidence under the ignored .local directory")
    if out == args.source.resolve():
        raise ValueError("Keep the previous A receipts intact")
    out.mkdir(parents=True, exist_ok=True)
    restore = out / "anchors.json"
    pair = read(args.credentials)
    if len(pair["accounts"]) != 2:
        raise ValueError("Need two isolated test accounts")
    if args.prepare_a:
        with login(pair["origin"], pair["accounts"][0]) as client:
            prepare_source(client, args.source)
    a_ids = read(args.source / "anchors.json")
    new_id = lambda label: str(uuid5(NAMESPACE_URL, a_ids["conversation"] + "/" + out.name + "/" + label))
    ids = read(restore) if restore.exists() else {"conversation": new_id("conversation"), "material": new_id("material")}
    report = {"run_id": out.name, "source_run": args.source.name, "stage": "login", "checks": {},
              "clock": "real, immediate check only", "started_utc": datetime.now(timezone.utc).isoformat()}
    def stage(label):
        report["stage"] = label
        save(restore, ids)
        save(out / "ledger.json", report)
    def check(name, passed):
        report["checks"][name] = bool(passed)
        stage(name)
        if not passed:
            raise AssertionError(name)
    try:
        with ExitStack() as stack:
            a, b = [stack.enter_context(login(pair["origin"], identity)) for identity in pair["accounts"]]
            check("distinct_owners", request(a, "GET", "/api/me")["id"] != request(b, "GET", "/api/me")["id"])
            snapshot(a, a_ids["conversation"], out / "a-before.json")
            snapshot(b, ids["conversation"], out / "b-before.json")
            for pos in (1, 2):
                payload = read(args.source / f"schedule-{pos}.json")["request"]
                timestamp = int(datetime.fromisoformat(payload["starts"]).timestamp())
                existing = [r for r in request(b, "GET", "/api/classroom/lessons") if r["course"] == payload["course"]
                            and r["term"] == payload["term"] and r["starts"] == timestamp]
                if not existing:
                    request(b, "POST", "/api/classroom/schedule", json=payload)
            name = read(args.source / "schedule-1.json")["request"]
            lessons = sorted((r for r in request(b, "GET", "/api/classroom/lessons") if r["course"] == name["course"]
                              and r["term"] == name["term"]), key=lambda r: r["starts"])
            expected = read(args.source / "lessons.json")
            check("identical_lesson_conditions", len(lessons) == 2 and
                  [(l["starts"], l["ends"], l["chapter"]) for l in lessons]
                  == sorted((l["starts"], l["ends"], l["chapter"]) for l in expected))
            ids["course"] = lessons[0]["course_id"]
            ids["lessons"] = [r["id"] for r in lessons]
            body = (args.source / "synthetic-input.txt").read_bytes()
            if b.get("/api/files/" + ids["material"]).status_code == 404:
                asset = read(args.source / "asset.json")
                request(b, "POST", "/api/files", params={"upload_id": ids["material"], "course_id": ids["course"],
                        "lesson_id": ids["lessons"][0], "name": asset["name"]}, content=body,
                        headers={"Content-Type": "application/octet-stream"})
            material_path = "/api/files/" + ids["material"]
            read_copy = b.get(material_path)
            read_copy.raise_for_status()
            check("material_hash_matches_a", hashlib.sha256(read_copy.content).digest() == hashlib.sha256(body).digest())
            check("material_ownership_isolated", a.get(material_path).status_code == 404 and
                  b.get("/api/files/" + a_ids["material"]).status_code == 404)
            cid = ids["conversation"]
            if b.get("/api/agent/conversations/" + cid).status_code == 404:
                request(b, "POST", "/api/agent/conversations", json={"id": cid, "title": out.name + " RC 练习"})
            check("conversation_ownership_isolated", a.get("/api/agent/conversations/" + cid).status_code == 404
                  and b.get("/api/agent/conversations/" + a_ids["conversation"]).status_code == 404)
            source = {"course_id": ids["course"], "asset_id": ids["material"], "page": 1}
            prompt = read(args.source / "question-request.json")["text"]
            detail = turn(b, out, cid, "question", prompt, source)
            question_run = read(out / "question-run.json")["id"]
            questions = [card for card in products(detail, "mastery_question", question_run) if matching_problem(card)]
            check("same_parameters_and_short_free_response", bool(questions))
            card = questions[-1]
            ids["question_id"] = card["question_id"]
            original = read(args.source / "selected-card.json")
            report["question_comparison"] = {"same_wording": card["prompt"] == original["prompt"],
              "same_difficulty": card.get("difficulty") == original.get("difficulty"),
              "a_difficulty": original.get("difficulty"), "b_difficulty": card.get("difficulty")}
            stage("submitting-independent-answer")
            answer = ("4.7 kΩ = 4700 Ω。1 µF = 10⁻⁶ F，1 nF = 10⁻⁹ F，因此 1 µF = 1000 nF，100 nF = 100/1000 µF = 0.1 µF = 10⁻⁷ F。"
                      "τ = RC = (4.7 × 10³ Ω)(100 × 10⁻⁹ F) = 4.7 × 10⁻⁴ s = 0.47 ms。"
                      "Ω·F = s，kΩ·µF 的系数为 10³ × 10⁻⁶ = 10⁻³，故直接得到 ms。")
            if re.search("µs|μs|微秒|kΩ.{0,6}nF|物理含义|充.?放电", card["prompt"], re.I):
                answer += "kΩ·nF 的系数为 10³ × 10⁻⁹ = 10⁻⁶，故 4.7 × 100 = 470 µs，再除以 1000 得 0.47 ms。"
            if re.search("物理含义|充.?放电|百分|达到终", card["prompt"]):
                answer += "对于理想一阶阶跃响应，经过一个 τ 已完成初末电压差的 1−e⁻¹，约 63.2%；放到零时剩初始电压的约 36.8%。"
            saved_answer = out / "answer-request.json"
            if saved_answer.exists():
                previous_answer = read(saved_answer)
                if previous_answer["mastery_answer"]["question_id"] != card["question_id"]:
                    raise ValueError("Saved answer belongs to a different question")
                answer = previous_answer["text"]
            final = turn(b, out, cid, "answer", answer, source, card["question_id"])
            grades = [g for g in products(final, "mastery_grade") if g.get("question_id") == card["question_id"]]
            check("correct_response_received_final_grade", any(g.get("is_correct") is True and g.get("final", True) for g in grades))
            sources = [m.get("data", {}).get("context", {}).get("source", {}) for m in final["messages"]]
            check("two_turns_bound_to_own_course", sum(s.get("course_id") == ids["course"] and s.get("asset_id") == ids["material"] for s in sources) >= 2)
            snapshot(a, a_ids["conversation"], out / "a-after.json")
            snapshot(b, cid, out / "b-after.json")
            stage("graded-and-immediate-surfaces-checked")
    except Exception as exc:
        report["error"] = type(exc).__name__
        save(out / "ledger.json", report)
        raise
    print(json.dumps({"case": report["run_id"], "stage": report["stage"], "checks": report["checks"]}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare-a", action="store_true", help="seed A with an actual wrong answer under --source")
    parser.add_argument("--source", required=True, type=Path, help="previous A run evidence")
    parser.add_argument("--credentials", required=True, type=Path, help="ignored local QA credential file")
    parser.add_argument("--out", required=True, type=Path)
    run(parser.parse_args())
