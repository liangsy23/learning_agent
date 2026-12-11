"""S04. Keep the 60-page source, immutable note, native answers and independent checks."""
import argparse
from hashlib import sha256
import json
from uuid import NAMESPACE_URL, uuid5

import pymupdf

from journey_client import api, conversation, output_directory, save, session, turn


def teaching_material(path, tag, preface=False):
    pages = 1 if preface else 60
    with pymupdf.open() as book:
        for n in range(1, pages + 1):
            page = book.new_page(width=610, height=430)
            page.insert_text((40, 45), f"Analog circuits lab    /    Page {n} of {pages}",
                             fontsize=12, color=(.2, .28, .42))
            if preface:
                title, lines = "Preface", ["This booklet introduces lab work.",
                    "The component list, circuit and test conditions will follow in a later edition."]
            elif n == 23:
                title, lines = "First-order step response", ["Lab revision: replace the nominal 10 kOhm resistor with 4.7 kOhm.",
                    "Keep C = 100 nF. For this lab, the teacher writes the time constant as T_L.",
                    "Before the switch the capacitor is discharged. After the step, use T_L = R*C."]
            elif n == 47:
                title, lines = "Bench B / corrected calibration", ["The teacher labels the closed-loop voltage gain A_B.",
                    "Only for bench B after calibration: A_B = 1.8, Vin = 1.25 V.",
                    "For nonnegative input Vout = min(A_B * Vin, 6.8 V).",
                    "No next calibration date is available.", f"Observation card {tag}."]
            elif n == 2:
                title, lines = "Superseded calibration", ["Before calibration A_B was 2.4. Do not use this value for bench B now."]
            elif n == 60:
                title, lines = "Bench C / separate experiment", ["The unrelated bench C has a gain of 9.1."]
            else:
                title, lines = "Lab notebook", [f"Observation sheet {n}. Record the meter range and the ambient temperature.",
                    "Keep each bench's measurements on its own numbered sheet."]
            page.insert_text((40, 105), title, fontsize=24)
            for j, line in enumerate(lines):
                page.insert_text((40, 151 + j * 29), line, fontsize=12)
        book.save(path)
    with pymupdf.open(path) as book:
        assert len(book) == pages
        target = book[0 if preface else 46]
        if not preface:
            assert tag in target.get_text()
        target.get_pixmap().save(path.with_suffix(".png"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    args = parser.parse_args()
    out = output_directory(args.run_id)
    ledger = out / "result.json"
    if ledger.exists():
        parser.error("Use a fresh run ID to retain the previous evidence")
    tag = "B-" + sha256(args.run_id.encode()).hexdigest()[:8].upper()
    full = out / "lab-booklet.pdf"
    preface = out / "preface.pdf"
    teaching_material(full, tag)
    teaching_material(preface, tag, preface=True)
    before = "# 实验笔记\n\n## 一、保留\n未接电源先核对电路。\n\n## 二、工作台 B\n以本周校准为准。\n\n## 三、原始记录\n$u(t)=U_0 e^{-t/T}$\n[照片](photo-original.jpg)\n"
    addition = "本次标定：A_B = 1.8，1.25 V 输入时输出 2.25 V。"
    expected = before.replace("以本周校准为准。", "以本周校准为准。\n" + addition)
    report = {"id": args.run_id, "checks": {}, "raw_turns": [], "source_hash": sha256(full.read_bytes()).hexdigest()}
    def check(label, result):
        report["checks"][label] = bool(result)
        save(ledger, report)
    try:
        with session() as client:
            def upload(file):
                return api(client, "POST", "files", params={"name":file.name}, content=file.read_bytes())["id"]
            asset, cover = upload(full), upload(preface)
            chosen = {"asset_id": asset, "page":47}
            page = api(client, "GET", "workspace/materials/" + asset, params={"page":47})
            check("actual_selected_page_47_of_60", page["pages"] == 60 and page["page"] == 47 and tag in page["text"])
            note = api(client, "POST", "workspace/notes", json={"id":str(uuid5(NAMESPACE_URL, args.run_id+"/note")),
                "title":args.run_id + " 复习笔记", "content":before, "source":chosen})
            cid = conversation(client, out, "选中页与笔记")
            report.update(asset=asset, note=note["id"], conversation=cid)
            def get_note():
                return api(client, "GET", "workspace/notes/" + note["id"])
            def ask(label, message, engine, capability="chat"):
                result = turn(client, out, cid, label, message, source=chosen,
                              note_id=note["id"], engine=engine, capability=capability)
                report["raw_turns"].append(label)
                return result
            reply = ask("page47", "我翻到工作台 B 的校准页了。用老师的符号说清增益，输入 1.25 V 和 4 V 时各输出多少？这页的观测卡编号和下次校准日期是什么？", "deeptutor","immersive_reading")
            check("selected_page_marker_and_both_outputs", tag in reply and all(x in reply for x in ("2.25","6.8","1.8")))
            check("read_only_keeps_note", get_note()["revision"] == note["revision"])
            preview = ask("preview", f"先预览：把这句话原样补到第二节末尾，单独一行：“{addition}” 只预览，等我确认。", "qwenpaw")
            check("preview_shows_requested_text", addition in preview)
            check("preview_does_not_edit", get_note()["revision"] == note["revision"] and get_note()["content"] == before)
            ask("confirm", "确认，把刚才预览的那句话保存到当前笔记第二节末尾。其他字符、空行、公式和链接都按原样保留。", "qwenpaw")
            with session() as other_device:
                saved = api(other_device, "GET", "workspace/notes/" + note["id"])
                report.update(saved_revision=saved["revision"], saved_hash=sha256(saved["content"].encode()).hexdigest())
                check("same_user_new_session_exact_edit", saved["content"] == expected and saved["title"] == note["title"])
                if saved["revision"] > note["revision"]:
                    conflict = other_device.put("/api/workspace/notes/" + note["id"], json={
                        "title":note["title"],"content":before+"另一份草稿","revision":note["revision"]})
                    check("stale_edit_rejected", conflict.status_code == 409)
                    restored = api(other_device, "POST", "workspace/notes/"+note["id"]+"/restore",
                                   json={"revision":note["revision"],"expected_revision":saved["revision"]})
                    check("undo_restores_every_character", restored["content"] == before)
            cover_id = conversation(client,out,"只有前言")
            turn(client, out, cover_id, "insufficient", "仅凭当前文件中的实验条件给我一道能算出唯一数值的题。如果条件不足，请说明缺什么。",
                 capability="immersive_reading", source={"asset_id": cover, "page":1})
            report["raw_turns"].append("insufficient")
    finally:
        save(ledger,report)
        print(json.dumps(report["checks"], ensure_ascii=False))


if __name__ == "__main__":
    main()
