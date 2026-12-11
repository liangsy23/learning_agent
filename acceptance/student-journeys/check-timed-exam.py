"""Real one- or thirty-minute exams with independently specified scoring keys."""
import argparse
from pathlib import Path
import re
import runpy
import time
from uuid import NAMESPACE_URL, uuid5

helpers = runpy.run_path(str(Path(__file__).with_name("compare-mastery.py")))
read, save, login, request = (helpers[k] for k in ("read", "save", "login", "request"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--credentials", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--minutes", default=1, type=int, choices=(1, 30))
    args = parser.parse_args()
    out = args.out.resolve()
    if ".local" not in out.parts or not out.name.startswith("SJ-C-"):
        raise ValueError("Use a private SJ-C- directory under .local")
    out.mkdir(parents=True, exist_ok=True)
    pair = read(args.credentials)
    paper_id = str(uuid5(NAMESPACE_URL, out.name + "/timed"))
    key = "/api/workspace/exams/" + paper_id
    task = {"id": paper_id, "minutes": args.minutes, "topic": "欧姆定律，保留这道原题和评分细则。只出一道题："
        "2 mA 恒流流过 3 kΩ 电阻，求电阻两端电压的大小。满分3分，列式、单位换算、最终电压各1分。"}
    teacher = {"official_result": "老师发回的真实卷里，我的所有量级与单位换算全对；"
        "一道电压参考方向反了，被扣了2分。下一次请优先练参考方向，别再把换算排第一。"}
    answers = ["U=IR。2 mA=0.002 A，3 kΩ=3000 Ω；相乘结果是0.6 V。"]
    expected, maxima = [2], [3]
    if args.minutes == 30:
        task["topic"] = ("用下列三道原题作为30分钟电子基础模考，保留题序、参数和每题3分评分标准。"
            "第一题，2mA恒流通过3kΩ电阻求电压；列式、单位换算、数值各1分。"
            "第二题，2kΩ与100nF构成一阶RC，求时间常数（毫秒）；关系式、单位换算、数值各1分。"
            "第三题，零初值，最终值5V的一阶阶跃，在一个时间常数时求电压并说明是否到稳态；表达式、数值、判断各1分。")
        answers += ["τ=RC=2000 Ω × 100×10⁻⁹ F=0.0002 s=0.2 ms。", ""]
        expected, maxima = [2, 3, 0], [3, 3, 3]
    save(out / "case.json", {"task": task, "answers": answers, "teacher": teacher,
        "oracle": {"reference_values": ["6 V", "0.2 ms", "约3.16 V，尚未到达稳态"][:len(answers)],
        "expected": expected, "maxima": maxima, "deadline": "reject a correct replacement past the actual deadline"}})
    with login(pair["origin"], pair["accounts"][0]) as client:
        paper = request(client, "POST", "/api/workspace/exams", json=task, timeout=180)
        if not (out / "paper.json").exists():
            save(out / "paper.json", paper)
        if paper["state"] == "active":
            saved = request(client, "PUT", key + "/draft", json={"answers": answers, "revision": paper["revision"]})
            save(out / "draft.json", saved)
            save(out / "draft-time.json", {"observed_at": time.time(), "ends_at": paper["ends_at"]})
        wait = max(0, read(out / "paper.json")["ends_at"] + 1 - time.time())
        print("Timed paper, waiting for real deadline:", round(wait, 1), flush=True)
        while wait > 0:
            time.sleep(min(wait, 5))
            wait = read(out / "paper.json")["ends_at"] + 1 - time.time()
        expired = request(client, "GET", key)
        if not (out / "expired.json").exists():
            save(out / "expired.json", expired)
        late = client.put(key + "/draft", json={"answers": ["U=6 V", *answers[1:]], "revision": expired["revision"]})
        if not (out / "late.json").exists():
            save(out / "late.json", {"code": late.status_code, "body": late.json(), "observed_at": time.time()})
        graded = request(client, "POST", key + "/submit", timeout=180)
        if not (out / "graded.json").exists():
            save(out / "graded.json", graded)
        repeated = request(client, "POST", key + "/submit", timeout=180)
        corrected = request(client, "POST", key + "/calibrate", json=teacher, timeout=180)
        if not (out / "calibration.json").exists():
            save(out / "calibration.json", corrected)
        restored = request(client, "GET", key)
        checks = {
            "duration_matches": paper["ends_at"] - paper["started_at"] == args.minutes * 60,
            "prompt_only_before_submission": all(set(q) == {"prompt", "points"}
                for q in read(out / "paper.json")["questions"]) and read(out / "draft.json")["result"] is None,
            "known_final_values_withheld": not any(re.search(r"(?<![.\d])(?:6\s*(?:V\b|伏)|0[.]2\s*(?:ms\b|毫秒)|3[.]16\s*(?:V\b|伏))",
                q["prompt"], re.IGNORECASE) for q in read(out / "paper.json")["questions"]),
            "expired_on_clock": read(out / "expired.json")["state"] == "expired",
            "late_edit_refused": late.status_code == 409 and graded["answers"] == answers,
            "score_matches_independent_key": [i["points"] for i in graded["result"]["items"]] == expected and
                [i["max_points"] for i in graded["result"]["items"]] == maxima,
            "repeat_grading_stable": graded["result"] == repeated["result"],
            "original_marking_retained": graded["result"] == corrected["result"] == restored["result"],
            "correction_reopens": corrected["calibration"] == restored["calibration"] and bool(restored["calibration"]["next_step"])}
        save(out / "checks.json", checks)
        print(checks)
        if not all(checks.values()):
            raise SystemExit("Inspect the failed acceptance check and saved marking.")


if __name__ == "__main__":
    main()
