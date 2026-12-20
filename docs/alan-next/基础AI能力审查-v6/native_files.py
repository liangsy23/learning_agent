"""Optional, billable. Only accepts synthetic fixtures generated here.
Run explicitly with --synthetic-files in an authorized DeepSeek environment.
Uses 1 h expiry and deletes each audit file immediately, checking the result.
This is independent of the Alan app. It does not read any local course files.
"""
import asyncio
import hashlib
import io
import json
import os
import re
import sys
from zipfile import ZipFile, ZIP_DEFLATED

import httpx


def make_pdf(lines):
    """Minimal PDF, built in memory. A None entry has graphics and no text."""
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            ("<< /Type /Pages /Count %d /Kids [%s] >>" % (len(lines), " ".join(f"{4+i*2} 0 R" for i in range(len(lines))))).encode(),
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i, line in enumerate(lines):
        stream = (b"0 0 1 rg 60 230 120 120 re f" if line is None else
                  ("BT /F1 11 Tf 36 724 Td " +
                   " 0 -17 Td ".join("("+line[j:j+70]+") Tj" for j in range(0,len(line),70))+" ET").encode())
        objs.extend([("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>" % (5+i*2)).encode(),
                     b"<< /Length %d >>\nstream\n"%len(stream)+stream+b"\nendstream"])
    data = b"%PDF-1.4\n"
    offsets = []
    for number, obj in enumerate(objs, 1):
        offsets.append(len(data))
        data += b"%d 0 obj\n"%number+obj+b"\nendobj\n"
    start = len(data)
    data += b"xref\n0 %d\n0000000000 65535 f \n"%(len(objs)+1)
    data += b"".join(b"%010d 00000 n \n"%n for n in offsets)
    return data+b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"%(len(objs)+1,start)

def sample():
    codes={1:"BK3J7U",17:"QA29VP",34:"ZS807D"}
    lines=[f"Section {i:02d}. "+("Record: "+codes[i]+"." if i in codes else "No record.")+
           " A supporting concept for revision. This slide presents background assumptions and definitions." for i in range(1,35)]
    raw=make_pdf(lines)
    return raw

def worksheet():
    ns = "http://schemas.openxmlformats.org/"
    ss = ns + "spreadsheetml/2006/main"
    rel = ns + "officeDocument/2006/relationships"
    pkg = ns + "package/2006/relationships"
    mime = "application/vnd.openxmlformats-officedocument.spreadsheetml."
    buf = io.BytesIO()
    with ZipFile(buf, "w", ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", f'<Types xmlns="{ns}package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="{mime}sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="{mime}worksheet+xml"/></Types>')
        z.writestr("_rels/.rels", f'<Relationships xmlns="{pkg}"><Relationship Id="rId1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml", f'<workbook xmlns="{ss}" xmlns:r="{rel}"><sheets><sheet name="Sheet" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", f'<Relationships xmlns="{pkg}"><Relationship Id="rId1" Type="{rel}/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet xmlns="{ss}"><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>BODY_1</t></is></c></row><row r="2"><c r="A2" t="inlineStr"><is><t>TAIL_117</t></is></c></row></sheetData></worksheet>')
    return buf.getvalue()


def fixtures():
    # No printed page numbers or record prefixes. A coverage question needs details from all three sections.
    pages = [
        "Harbor survey. Dispatch plan for the Oriole route. The original start is 06:35 at pier K9.",
        "Check the rain gauge before departure.", "Carry a spare logbook on the north pier.",
    ] + ["Window observation for route "+str(i)+". Log the number of moored boats on the survey." for i in range(13)]
    pages += ["Revision from the harbor master. Pier K9 will close for repairs. Move to pier T4, leaving at 07:12."]
    pages += ["Collect the survey equipment from locker "+str(i)+". Only trained staff should operate it." for i in range(16)]
    pages += ["Final amendment. Confirm pier T4, departure 07:47. Bring the coded ticket HET-893."]
    assert len(pages) == 34
    yield "brief.pdf", make_pdf(pages), "application/pdf", "text_recognition", [
        "给我讲一下这个课件。用三行概括最初的通知、中途的变更和最终结论，写出每次的地点、时间和需要携带的凭证，缺失的内容就说缺失。",
        "这份没有印页码的文件，物理第 17 页和第 34 页各讲了什么？给出原文中的具体信息。如果没有页边界，请注明。"]
    q = "请按顺序列出课件中所有记录的校验码，只输出实际找到的校验码，用逗号分隔。"
    qp = "第17页和第34页的 Record 分别是什么？按页码顺序只列出这两个校验码，没读到就写缺失。"
    v = "附件中唯一的实心图形是什么颜色和形状？只回答颜色及形状，没看到就写缺失。"
    yield "lecture.pdf", sample(), "application/pdf", "text_recognition", [q, qp]
    yield "diagram.pdf", make_pdf(["Diagram in next slide",None,"Conclusion"]), "application/pdf", "rich_layout_recognition", [v]
    yield "table.xlsx", worksheet(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "user_data", ["只返回工作表中 A2 的完整内容，没读到就写缺失。"]
    yield "values.csv", ("value\n"+"0.15\n"*1250+"R7F37\n").encode(), "text/csv", "user_data", ["请只返回表格最后的含字母标记。没有则只写缺失。"]
    yield "handout.md", ("INTRO\n"+"a"*3000+"\nEND_LM93HF").encode(), "text/markdown", "user_data", ["请返回附件中最后一行的完整标记，包含前缀和下划线。如果材料中没有这样的标记就写缺失。"]


async def audit(api, model_name, fixture):
    name, data, mime, purpose, questions = fixture
    result = dict(sample=name, size=len(data), sha256=hashlib.sha256(data).hexdigest(), purpose=purpose, answers=[])
    file_id = None
    try:
        resp = await api.post("/files", files=[
            ("purpose",(None,purpose)),
            ("expires_after[anchor]",(None,"created_at")),
            ("expires_after[seconds]",(None,"3600")),
            ("file",(name,data,mime))])
        result["upload_http"] = resp.status_code
        resp.raise_for_status()
        meta = resp.json()
        file_id = meta["id"]
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", file_id):
            raise ValueError("invalid file reference")
        if "expires_at" in meta and "created_at" in meta:
            result["ttl"] = meta["expires_at"] - meta["created_at"]
        for question in questions:
            blocks = [{"type":"file","file_id":file_id},{"type":"text","text":question}]
            request = {"model":model_name,"messages":[{"role":"user","content":blocks}],
                       "thinking":{"type":"disabled"},"temperature":0,"max_tokens":360 if name=="brief.pdf" else 128}
            answer = await api.post("/chat/completions", json=request)
            row = dict(question=question, http=answer.status_code)
            result["answers"].append(row)
            answer.raise_for_status()
            obj = answer.json()
            row["answer"] = obj["choices"][0]["message"]["content"].replace(file_id, "[id]")
            row["reason"] = obj["choices"][0]["finish_reason"]
            row["input_tokens"] = obj.get("usage",{}).get("prompt_tokens")
    except Exception as exc:
        result["error"] = type(exc).__name__
    finally:
        if file_id and re.fullmatch(r"[a-zA-Z0-9_-]+", file_id):
            path = "/files/" + file_id
            result["cleanup"] = []
            for attempt in range(3):
                try:
                    gone = await api.delete(path)
                    check = await api.get(path)
                    check_msg = check.json().get("error",{}).get("message","").split("(request_id:")[0].strip().replace(file_id,"[id]")[:130] if check.status_code >= 400 else ""
                    deleted = gone.status_code == 404 or (gone.is_success and bool(gone.json().get("deleted")))
                    absent = check.status_code == 404 or (check.status_code == 400 and any(
                        t in check_msg.lower() for t in ("not found", "does not exist", "deleted", "不存在")))
                    result["cleanup"].append(dict(delete_http=gone.status_code,deleted=deleted,check_http=check.status_code,check=check_msg))
                    result["removed"] = deleted and absent
                    if deleted or absent:
                        break
                except httpx.HTTPError:
                    result["cleanup_retry"] = attempt + 1
                await asyncio.sleep(1)
    return result


async def main(key, model_name):
    if model_name != "deepseek-flash" or not key:
        raise RuntimeError("Unexpected model or missing authorization")
    async with httpx.AsyncClient(base_url="https://api.deepseek.com", timeout=140, trust_env=False,
                                 headers={"Authorization":"Bearer "+key}) as api:
        for fixture in fixtures():
            result = await audit(api, model_name, fixture)
            print(json.dumps(result, ensure_ascii=False), flush=True)
            if result.get("upload_http") in (401,403,429) or (result.get("upload_http") in (200,201) and not result.get("removed")):
                break


if __name__ == "__main__":
    if sys.argv[1:] != ["--synthetic-files"]:
        raise SystemExit("Opt in explicitly with --synthetic-files. Calls are billable.")
    asyncio.run(main(os.environ["DEEPSEEK_API_KEY"], "deepseek-flash"))
