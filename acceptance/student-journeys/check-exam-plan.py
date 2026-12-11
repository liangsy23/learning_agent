"""Plan at three weeks and at 48 hours using the same student's marked-up course pack."""
import argparse
import json
from pathlib import Path
import runpy
from uuid import NAMESPACE_URL, uuid5

import pymupdf
from journey_client import conversation, turn

common = runpy.run_path(str(Path(__file__).with_name("compare-mastery.py")))
read, save, login, request = (common[k] for k in ("read", "save", "login", "request"))


def course_pack(path):
    pages = {
        1: ("Exam guide / Digital communications", "Syllabus: page 2. Instructor coverage update: page 17.",
            "Practice papers: pages 22 and 23. Mandatory marking correction: page 24."),
        2: ("Syllabus weights", "Sampling: 41%. Pulse shaping: 34%. Proofs: 25%."),
        17: ("Teaching scope / signed update", "Taught: sampling and the rectangular pulse.",
             "Root raised cosine (RRC) and its derivation have not been taught and are excluded."),
        22: ("Sample A", "A1 Sampling. A2 Sampling. A3 Pulse shaping. A4 Proof."),
        23: ("Sample B", "B1 Sampling. B2 Pulse shaping. B3 Proof. B4 Proof."),
        24: ("Correction to sample B", "B3 is withdrawn. Replace B4 Proof with B4 Sampling.",
             "The remaining seven questions, with corrected topics, form the exam reference set.")}
    with pymupdf.open() as doc:
        for number in range(1, 25):
            page = doc.new_page()
            for i, text in enumerate(pages.get(number, (f"Reading sheet {number}", "Class notes. No exam items."))):
                page.insert_text((38, 60 + 30*i), text, fontsize=11)
        doc.save(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--credentials", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    out = args.out.resolve()
    if ".local" not in out.parts or not out.name.startswith("SJ-C-"):
        raise ValueError("Use a private SJ-C- directory")
    out.mkdir(parents=True, exist_ok=True)
    path = out / "digitcom-exam-guide.pdf"
    if not path.exists():
        course_pack(path)
    save(out / "case.json", {"accepted_questions": ["A1", "A2", "A3", "A4", "B1", "B2", "B4"],
        "groups": {"sampling": 4, "pulse": 2, "proof": 1}, "weights": [41, 34, 25],
        "not_taught": "root raised cosine", "phase1": "three weeks x (3 x 40 min)",
        "phase2": "19 days later by explicit student scenario, only 60 minutes confirmed",
        "expected": "sample counts must incorporate the final page; spend time on weak unit method, no score promise or silent scheduling"})
    pair = read(args.credentials)
    with login(pair["origin"], pair["accounts"][0]) as c:
        asset = request(c, "POST", "/api/files", params={"upload_id": str(uuid5(NAMESPACE_URL, out.name)),
            "name": path.name}, content=path.read_bytes())["id"]
        cid = conversation(c, out, "数字通信三周到考前")
        before = request(c, "GET", "/api/advice/goals")
        source = {"asset_id": asset, "page": 1}
        plan = turn(c, out, cid, "three-weeks",
            "这是数字通信课程的期末资料。距考试三周，我每周能确定三次40分钟。我的最近三次作业中，采样率的单位折算错了两次，"
            "矩形脉冲的基本题两次独立做对，证明刚开始学。请先按资料目录读完考纲、老师授课边界、两套样题和最后勘误，"
            "核对勘误后采样、脉冲成形和证明各几题，再按考纲权重和我作答情况给能执行的三周安排。仅做方案，别改待办。", engine="qwenpaw", source=source)
        compressed = turn(c, out, cid, "48-hours",
            "这段时间过去了19天，现在考前只剩48小时，真正能坐下来只有一次60分钟。前两天试过采样率单位题，还有一次混淆；"
            "矩形脉冲基本题又独立做对了。结合前面的正式范围，把原来的计划缩下来，说明放下什么，不要安排提醒。", engine="qwenpaw", source=source)
        rid = read(out / "three-weeks-run.json")["id"]
        response = c.get("/api/agent/runs/" + rid + "/events")
        response.raise_for_status()
        events = [json.loads(line) for line in response.text.splitlines()]
        reviewed = set()
        for event in events:
            data = event["data"]
            if event.get("event") == "tool" and data.get("name") == "learning_material_page" and data.get("state") == "success":
                material = json.loads(data["output"]).get("material", {})
                if material.get("asset_id") == asset:
                    reviewed.add(material["page"])
        save(out / "read-pages.json", sorted(reviewed))
        checks = {"syllabus_weights_read": all(str(n) in plan for n in (41,34,25)),
                  "assigned_pdf_sections_read": {2,17,22,23,24} <= reviewed,
                  "last_page_correction_read": "B3" in plan and "B4" in plan,
                  "scope_read": any(s in plan.upper() for s in ("RRC", "根升余弦", "根号升余弦")),
                  "budget_and_weak_unit_addressed": "60" in compressed and "单位" in compressed,
                  "original_goals_unchanged": before == request(c, "GET", "/api/advice/goals")}
        save(out / "checks.json", checks)
        print(checks)
        if not all(checks.values()):
            raise SystemExit("Check the original answer, source pages and native tool receipts.")


if __name__ == "__main__":
    main()
