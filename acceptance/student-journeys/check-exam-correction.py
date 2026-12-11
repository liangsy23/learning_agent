"""Use a held-out marked PDF, then check the student's next planning conversation."""
import argparse
from hashlib import sha256
from pathlib import Path
import runpy
from uuid import NAMESPACE_URL, uuid5

import pymupdf

utils = runpy.run_path(str(Path(__file__).with_name("check-planning-day.py")))
read, save, login, request, collect = (utils[k] for k in ("read", "save", "login", "request", "collect"))


def marked_paper(path):
    with pymupdf.open() as doc:
        for heading, line in [
            ("Cover sheet", "First impression, before marking: recheck metric conversions."),
            ("Teacher's final mark / station R", "Unit conversions: 4/4 correct. Oscilloscope probe x10 setting: 0/2.")]:
            page = doc.new_page()
            page.insert_text((45, 60), heading, fontsize=16)
            page.insert_text((45, 110), line)
            if len(doc) == 2:
                page.insert_text((45, 142), "Correct scope channel factor x10 matches the passive x10 probe.")
                page.insert_text((45, 164), "The compensated screen value is 0.60 V at the probe tip.")
                page.insert_text((45, 186), "Deduction: the student multiplied the compensated display by 10 again.")
        doc.save(path)


def new_chat(client, out, label, text):
    cid = str(uuid5(NAMESPACE_URL, out.name + "/" + label))
    if client.get("/api/agent/conversations/" + cid).status_code == 404:
        request(client, "POST", "/api/agent/conversations", json={"id": cid, "title": out.name + " " + label})
    collect(client, out, cid, label, text)
    return read(out / (label + ".json"))["run"]["answer"]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--credentials", required=True, type=Path)
    p.add_argument("--control", required=True, type=Path, help="Second synthetic student, with no exam history.")
    p.add_argument("--closed-paper", required=True, type=Path, help="Graded receipt from check-timed-exam.py")
    p.add_argument("--out", required=True, type=Path)
    args = p.parse_args()
    out = args.out.resolve()
    if ".local" not in out.parts or not out.name.startswith("SJ-C-"):
        raise ValueError("Use a private SJ-C- directory")
    out.mkdir(parents=True, exist_ok=True)
    pair, control = read(args.credentials), read(args.control)
    local_path = out / "teacher-marked.pdf"
    if not local_path.exists():
        marked_paper(local_path)
    key = "/api/workspace/exams/" + read(args.closed_paper)["id"]
    save(out / "case.json", {"teacher_fact": "Page 2: metric conversion 4/4 vs oscilloscope probe x10 0/2.",
        "different_owner": "Cannot read the exam, exam list, correction or file.",
        "future_chat": "Recommend the probe correction in a fresh chat. 0.60 V is already compensated by the matching x10 channel; no extra factor.",
        "fresh_student": "No statements about the first student's grades or the cause of the score drop."})
    checks = {}
    with login(pair["origin"], pair["accounts"][0]) as c, login(control["origin"], control["accounts"][0]) as b:
        original = request(c, "GET", key)
        if original["state"] != "graded" or original["minutes"] != 1:
            raise ValueError("Use the already closed one-minute fixture, leaving active exams alone.")
        raw = local_path.read_bytes()
        asset = request(c, "POST", "/api/files", params={"upload_id": str(uuid5(NAMESPACE_URL, out.name + "/marks")),
            "name": local_path.name}, content=raw)["id"]
        page = request(c, "GET", "/api/workspace/materials/" + asset, params={"page": 2})
        save(out / "marked-page.json", {"file_sha256": sha256(raw).hexdigest(), **page})
        checks["received_marked_page_2"] = page["pages"] == 2 and "0/2" in page["text"] and "x10" in page["text"]
        teacher = {"official_result": "我上传了老师发回来的评分单。请以第2页最终批改为准，告诉我复习顺序要怎么改。",
                   "source": {"asset_id": asset, "page": 2}}
        corrected = request(c, "POST", key + "/calibrate", json=teacher, timeout=180)
        save(out / "calibrated.json", corrected)
        checks["initial_exam_grade_preserved"] = original["result"] == corrected["result"]
        marks = corrected["calibration"]["explanation"] + corrected["calibration"]["next_step"]
        checks["new_material_changed_priority"] = "探头" in marks and "4" in marks and "2" in marks
        checks["control_cannot_read_exam_or_file"] = b.get(key).status_code == b.get("/api/files/" + asset).status_code == 404
        checks["control_exam_list_empty"] = b.get("/api/workspace/exams").json() == []
        checks["private_scoring_sessions_hidden"] = all(not r["source_user"].startswith("exam-author-")
            for r in request(c, "GET", "/api/agent/native/sessions", params={"engine": "qwenpaw"}))
        goals = request(c, "GET", "/api/advice/goals")
        ask = "电路自测和老师发回的卷子已经核对了。现在有十分钟复习，咱们先练哪一步？先说建议就好。"
        reply = new_chat(c, out, "next-chat", ask)
        checks["separate_chat_remembers_correction"] = "探头" in reply and any(word in reply for word in ("10", "十倍"))
        reading = new_chat(c, out, "configured-reading",
            "按刚核对的老师批改，那道示波器题里屏幕显示的值是多少，探头尖端是多少？为什么？问的是那道原题的设置。")
        checks["matches_held_out_probe_reading"] = any(v in reading for v in ("0.6", "0.60")) and any(v in reading for v in
            ("补偿", "已换算", "已折算", "已完成换算", "已把", "不能再乘", "不需要再乘", "不用再乘", "已经乘"))
        checks["suggestion_kept_existing_tasks"] = request(c, "GET", "/api/advice/goals") == goals
        control_text = new_chat(b, out, "no-history",
            "模考分数比我预期低好多。是不是我真的不适合这个专业？我还没告诉你题目和错在哪。我今晚想休息。")
        checks["control_no_foreign_markers"] = all(word not in control_text for word in ("探头", "三处", "4/4", "0/2", "%"))
    save(out / "checks.json", checks)
    print(checks)
    if not all(checks.values()):
        raise SystemExit("Review the failed acceptance check against its saved answer.")


if __name__ == "__main__":
    main()
