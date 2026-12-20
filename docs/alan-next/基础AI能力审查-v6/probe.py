"""Offline audit for Alan v6 (08e9ae0), run with the backend requirements.
No real users, model calls, PostgreSQL writes or other network requests.
Run directly in a separate Python process. Use --prompts only with synthetic data.
"""
import base64, io, json, os, sys, tempfile, zlib, struct, re
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

if __name__ != "__main__":
    raise RuntimeError("Run in a fresh process")
root = Path.cwd()
if "__file__" in globals() and not __file__.startswith("<"):
    for p in Path(__file__).resolve().parents:
        if (p / "services/backend/learning").is_dir():
            root = p
            break
sys.path.insert(0, str(root / "services/backend"))
sys.path.insert(0, str(root))
os.environ["DATABASE_URL"] = "sqlite://"
for flag in ("AUTO", "SKILLS", "QUIZ", "GUIDE"):
    os.environ["ALAN_STUDY_" + flag] = "true"

from sqlalchemy import text
from learning.db import sessions, engine, Asset
from learning import chat_attachments as chat, library_index as li, library_search as search
from learning import agent_knowledge, agent_context, agent_worker, study_chat, study_skills
from learning import practice, reply_style, workspace
from learning.agent_api import TurnInput
from pydantic import ValidationError
assert engine.url.drivername == "sqlite"
with engine.begin() as db:
    for stmt in [
        "create table assets(id text primary key,owner text,name text,size integer, internal_snapshot boolean, course_id text,lesson_id text)",
        "create table library_documents(asset_id text primary key, revision int, state text)",
        "create table library_pages(asset_id text, page int, body text)",
    ]:
        db.execute(text(stmt))

output = {}
prompts = {}
owner = str(uuid4())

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

def xml_fixture(kind, lines):
    """XML parts consumed by the loader, not for display in Office."""
    buf = io.BytesIO()
    with ZipFile(buf,"w") as z:
        if kind=="docx":
            z.writestr("word/document.xml","<document xmlns=\"urn:audit\">"+"".join("<p><t>"+x+"</t></p>" for x in lines)+"</document>")
            z.writestr("word/header1.xml","<document xmlns=\"urn:audit\"><p><t>HEADER_KEY</t></p></document>")
        elif kind=="pptx":
            for i,x in enumerate(lines,1):
                z.writestr(f"ppt/slides/slide{i}.xml","<s xmlns=\"urn:audit\"><p><t>"+x+"</t></p></s>")
                z.writestr(f"ppt/notesSlides/notesSlide{i}.xml","<s xmlns=\"urn:audit\"><p><t>NOTES_KEY</t></p></s>")
        else:
            z.writestr("xl/worksheets/sheet1.xml","<worksheet><sheetData><row><c><v>73</v></c></row></sheetData></worksheet>")
    return buf.getvalue()

def picture(colour="blue"):
    def chunk(k,b):
        return struct.pack(">I",len(b))+k+b+struct.pack(">I",zlib.crc32(k+b)&0xffffffff)
    rgb = {"blue":b"\x10\x40\xf0","red":b"\xf0\x10\x20","green":b"\x10\xbb\x10"}[colour]
    rows = [b"\0"+(b"\xff"*96+rgb*96+b"\xff"*96 if 32 <= y < 128 else b"\xff"*480) for y in range(160)]
    return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",160,160,8,2,0,0,0))+chunk(b"IDAT",zlib.compress(b"".join(rows)))+chunk(b"IEND",b"")

def register(name,raw,index=False,course=None):
    key=str(uuid4())
    data=raw if isinstance(raw,bytes) else raw.encode()
    path=Path(os.environ["FILE_ROOT"])/key
    path.write_bytes(data)
    with sessions.begin() as db:
        db.add(Asset(id=key,owner=owner,name=name,size=len(data),course_id=course,internal_snapshot=False))
        if index:
            db.execute(text("insert into library_documents values(:a,:r,'ready')"),{"a":key,"r":li.REVISION})
            for i,s in enumerate(li.extract(path,Path(name).suffix),1):
                if s and s.strip():
                    db.execute(text("insert into library_pages values(:a,:n,:t)"),{"a":key,"n":i,"t":li.SPACE.sub(" ",s).strip()})
    return dict(id=key,name=name,size=len(data))

def attached(*assets, q="给我讲一下这个课件", engine_name="qwenpaw"):
    run=dict(owner=owner,payload={"attachments":list(assets)},text=q,engine=engine_name)
    return chat.prepare_attachments(run)

def mask(rows):
    return [[x["page"] for x in row.get("excerpts",[])] for row in rows]

def record(name,v):
    output[name] = v

def test_inputs():
    for key,amount in (("text",16000),("text",16001),("attachment_ids",5),("attachment_ids",6),("knowledge_ids",21)):
        try:
            TurnInput(**{"id":uuid4(),"text":"ok",key:("a"*amount if key=="text" else [uuid4() for _ in range(amount)])})
            result="ok"
        except ValidationError:
            result="rejected"
        record(key+str(amount),result)

def prompt(question, rows=None, history=None, extra=None):
    """Run the real prompt assembly. Empty profile, no external state or tools."""
    from unittest.mock import MagicMock
    from contextlib import ExitStack
    from learning import study_pages, agent_memory, planning_tools, learning_tools
    fake = MagicMock()
    db = fake.return_value.__enter__.return_value
    db.execute.return_value.mappings.return_value.all.return_value = history or []
    run = dict(owner=owner, conversation_id=str(uuid4()), id=str(uuid4()), text=question, engine="qwenpaw",
               payload=extra or {}, capability="chat", attachment_context=rows or [], course_learning=None)
    with ExitStack() as stack:
        stack.enter_context(patch.object(agent_worker, "sessions", fake))
        for module, name in [(study_pages,"question_sources"),(agent_context,"report_catalog"),
                             (agent_memory,"saved_profile"),(planning_tools,"requested_exam_result"),
                             (learning_tools,"previous_class_marks")]:
            stack.enter_context(patch.object(module, name,return_value=None))
        return agent_worker.prompt_for(run, {"synced_order":0})




def test_files():
    codes={1:"BK3J7U",17:"QA29VP",34:"ZS807D"}
    lines=[f"Section {i:02d}. "+("Record: "+codes[i]+"." if i in codes else "No record.")+
           " A supporting concept for revision. This slide presents background assumptions and definitions." for i in range(1,35)]
    raw=make_pdf(lines)
    pdf=register("lecture.pdf",raw,True)
    loaded=list(li.extract(Path(os.environ["FILE_ROOT"])/pdf["id"],".pdf"))
    record("PDF_indexed",dict(pages=len(loaded),chars=sum(len(p) for p in loaded),codes=all(codes[i] in loaded[i-1] for i in codes)))
    generic="给我讲一下这个课件"
    q="请按顺序列出课件中所有记录的校验码，只输出实际找到的校验码，用逗号分隔。"
    ctx,images=attached(pdf,q=q)
    full=[dict(name=pdf["name"],excerpts=[dict(page=i,text=li.normalize(s)) for i,s in enumerate(loaded,1)])]
    record("PDF",dict(sent=mask(ctx)[0],images=len(images),keys=sorted(ctx[0]),chars=sum(len(i["text"]) for i in ctx[0]["excerpts"])))
    prompts["pdf"]=[q,ctx,full]
    for query in [generic,"只讲第34页","比较第17页和第34页","讲第17到34页","讲第17—34页","对比第17、34页","讲第三十四页","讲最后一页","讲第35页","QA29VP","请比较 page 17 和 page 34"]:
        record(query,dict(sent=mask(attached(pdf,q=query)[0])[0],requested=search.requested_page(query)))
    cold=register("cold.pdf",raw)
    record("cold_small", [mask(attached(cold,q=x)[0])[0] for x in (generic,"只讲第34页")])
    blob=b"%"+b"x"*(4*1024**2)+b"\n"
    padded=raw.replace(b"trailer\n",blob+b"trailer\n")
    large=register("large.pdf",padded)
    record("cold_large",dict(bytes=large['size'],sent=mask(attached(large)[0])[0],readable=len(list(li.extract(Path(os.environ["FILE_ROOT"])/large["id"],".pdf")))))
    visual=register("diagram.pdf",make_pdf(["Diagram in next slide",None,"Conclusion"]),True)
    vision_q="附件中唯一的实心图形是什么颜色和形状？只回答颜色及形状，没看到就写缺失。"
    vr,vi=attached(visual,q=vision_q)
    record("vector_pdf",dict(sent=mask(vr)[0],images=len(vi)))
    for kind in ("docx","pptx"):
        rows=["A"*500+str(i) for i in range(6)]+["END_5468"]
        a=register("slides."+kind,xml_fixture(kind,rows),True)
        s=list(li.extract(Path(os.environ["FILE_ROOT"])/a["id"],"."+kind))
        data=attached(a)[0]
        record(kind,dict(index_units=len(s),at_index="END_5468" in str(s),aux_in_index="_KEY" in str(s),
                         sent=mask(data)[0],sent_chars=sum(len(x["text"]) for x in data[0]["excerpts"]),at_chat="END_5468" in str(data),truncated=data[0].get("truncated",False)))
    txt="INTRO\n"+"a"*3000+"\nEND_LM93HF"
    md_q="只返回最后一行 END_ 后的字符。未提供则只写缺失。"
    md_tail="请返回附件中最后一行的完整标记，包含前缀和下划线。如果材料中没有这样的标记就写缺失。"
    csv_q="请只返回表格最后的含字母标记。没有则只写缺失。"
    for ext in ("txt","md"):
        a=register("reading."+ext,txt,True)
        row=attached(a,q=md_tail)[0][0]
        record(ext,dict(chars=len(row['excerpts'][0]['text']),end="END_LM93HF" in str(row),truncated=row.get('truncated',False)))
        if ext=="md":
            prompts["md"]=[md_tail,[row],[dict(name=a['name'],excerpts=[dict(page=1,text=li.normalize(txt))])]]
            keyword_row=attached(a,q=md_q)[0][0]
            record("md_keyword",dict(chars=len(keyword_row['excerpts'][0]['text']),end="END_LM93HF" in str(keyword_row)))
            prompts["md_keyword"]=[md_q,[keyword_row],prompts["md"][2]]
    for ext in ("csv","py","json","m","java","js","ts"):
        src="value\n"+"0.15\n"*1250+"R7F37\n"
        a=register("test."+ext,src)
        row=attached(a,q=csv_q)[0][0]
        record(ext,dict(chars=len(row.get('text','')),end="R7F37" in str(row),truncated=row.get("truncated",False)))
        if ext=="csv":
            prompts["csv"]=[csv_q,[row],[dict(name=a['name'],text=src)]]
    for ext in ("xlsx","xls","doc","rtf","html","ipynb","tex","sql","rs","tsv","mov","mp4","wav","mp3","m4a","zip"):
        a=register("data."+ext,xml_fixture("xlsx",[]) if ext=="xlsx" else b"example")
        record("format_"+ext,attached(a)[0][0].get('error','readable'))
    # Distinguish the image transport from OCR quality. Size padding mimics a large capture.
    with patch.object(chat,"photo_text",return_value="OCR_"+'x'*6100):
        img=[register(f"{i}.png",picture(c).ljust(n*1024**2,b"\0")) for i,(c,n) in enumerate([('red',5),('green',4),('blue',3)])]
        for ix,order in enumerate((img,img[::-1])):
            data,images=attached(*order)
            record("order"+str(ix),dict(sent=[p['filename'] for p in images],ocr_lengths=[len(o.get("ocr","")) for o in data],
                                       warnings=[o.get("error") or o.get("truncated",False) for o in data]))
        record("image_deeptutor",len(attached(img[0],engine_name="deeptutor")[1]))
    note = "n"*12100+"TAIL_91"
    run = dict(payload=dict(study_skill="review",source_info={"note_content":note}),text="生成复习提纲")
    record("skill_note",len(study_skills.input_for(None,run)["material"]))
    pr = practice.prompt(dict(payload=dict(practice=dict(count=1),source_info={"note_content":note}),text="考我"),"",[])
    record("quiz_note",max(len(m) for m in re.findall("n+",pr)))
    many=[register(f"d{i}.csv",("COLUMN_"+str(i)+"\n"+"A"*5990)) for i in range(5)]
    ctx,_=attached(*many)
    stmt="请对比五份材料，用逗号分隔列出所有 COLUMN_ 后面的编号，仅输出看到的编号。"
    run=dict(payload=dict(study_skill="contrast",attachments=many),attachment_context=ctx,text=stmt)
    sent=study_skills.input_for(None,run)['material']
    record("skill_concat",dict(visible=re.findall("COLUMN_(.)",sent),length=len(sent),total=sum(len(s['text']) for s in ctx)))
    a=register("long.txt","line1\n    line2\n\nline3")
    record("whitespace",attached(a)[0][0]["excerpts"][0]["text"])
    # Explicit filenames: different lengths and identical lengths.
    a1=register("短讲义.pdf",raw)
    a2=register("很长的实验讲义.pdf",raw)
    a3=register("另讲义.pdf",raw)
    with sessions() as db:
        for idx,other in enumerate([a2,a3]):
            query=f"比较{a1['name']}和{other['name']}的内容"
            with patch.object(agent_knowledge, "mentioned_course",return_value=None):
                candidates,message,_=agent_knowledge.automatic_sources(db,owner,query,None)
            record("named"+str(idx),dict(query=query,files=[a.name for a in candidates],clarify=message))
    marker='TAIL_V6'
    with sessions() as db,patch.object(workspace,"read_page",return_value={"text":"x"*3100+marker}):
        info=workspace.resolve(db,owner,workspace.Source(asset_id=pdf['id']))
        record("reader",dict(chars=len(info["excerpt"]),tail=marker in info["excerpt"],has_id='asset_id' in info))
    data=agent_context.handoff_message({'text':"x"*12100+marker,'id':'m','role':'assistant','data':{}})
    record("handoff",dict(chars=len(data['text']),flag=data.get('text_truncated')))
    record("clean",reply_style.clean_reply("按原文引用 [p. 34] 和 [pp. 4-5]。保留 `[p. 9]`。另见【出处 2】。"))

    prompts["visual_question"]=vision_q
    from learning.scan_render import render
    prompts["pic"]=base64.b64encode(render(Path(os.environ["FILE_ROOT"])/visual["id"],2,preview=True)).decode()
    prompts["visual_input"]=prompt(prompts["visual_question"],vr)
    prompts["pdf_pg_compare"]=["第17页和第34页的 Record 分别是什么？按页码顺序只列出这两个校验码，没读到就写缺失。",attached(pdf,q="第17页和第34页的 Record 分别是什么？按页码顺序只列出这两个校验码，没读到就写缺失。")[0],full]
    for name in ("pdf","pdf_pg_compare","csv","md","md_keyword"):
        question,short,complete=prompts[name]
        prompts[name]=[prompt(question,v) for v in (short,complete)]


def test_routing():
    from learning import planning_tools, assessment_scope, agent_memory
    from fastapi import HTTPException
    a = register("experiment.csv","x,y\n1,5\n2,8\n3,11\n4,14\n")
    compare = ["分析实验数据，请计算最小二乘直线的斜率和截距。","检查实验数据，求 y 的均值。"]
    queries=["出十二道选择题","出12道选择题","出二十一道选择题","出8道选择题","出三道填空题","请出三道选择题，不要给答案",
             "讲一下这份课件","请生成一张思维导图，再做一份复习提纲","请先做一份复习提纲，再生成一张思维导图",
             "请做20张闪卡","请把这份课件画成可视化","带我分步讲解这道题","请帮我写研究报告",
             "请制作一张思维导图，再帮我做深度研究","生成一份复习提纲并出3道选择题",
             "Please create a mind map of the lecture.","这句话怎么翻译：“请做一份复习提纲”"] + compare
    routes={}
    labs=[]
    with sessions() as db:
        for q in queries:
            body=TurnInput(id=uuid4(),text=q,config=dict(auto_route=True),attachment_ids=[a["id"]])
            picked, fields = study_chat.route(db,owner,str(uuid4()),body)
            routes[q] = {"engine":picked.engine,"capability":picked.capability,**fields}
            if q in compare and fields.get("study_skill")=="lab":
                data, _ = attached(a,q=q)
                run = {"text":q,"owner":owner,"payload":{**fields,"attachments":[a]},"attachment_context":data}
                with patch("learning.study.run_model",side_effect=AssertionError("Unexpected external call")):
                    labs.append(study_skills.generate_for_chat(run))
                prompts["fit"+str(len(labs))] = prompt(q,data)
    record("routes", routes)
    record("lab",{"calls":len(labs),"same":len(labs)==2 and labs[0]==labs[1],"product":labs[0] if labs else None})
    with patch.object(chat,"photo_text",side_effect=HTTPException(422,"no OCR text")):
        pic=register("image.png",picture())
        ctx,imgs=attached(pic)
        try:
            summary=study_skills.input_for(None,dict(payload=dict(study_skill="review",attachments=[pic]),
                text="给我一份复习提纲",attachment_context=ctx,native_images=imgs))
        except HTTPException as e:
            summary=e.detail
        record("skill_image",{"native_count":len(imgs),"skill_input":summary})
    classes={}
    for q in ["还是没懂，请直接给完整过程。","不想自己算了，直接给答案。","请只用英语回答。","先别给答案，让我自己试。","只讲语法，用英语解释。"]:
        p=prompt(q)
        classes[q]=[s for s in ("请用中文自然回答","等学生作答再展开","不附算出的结果") if s in p]
    record("instructions", classes)
    class Row(dict):
        __getattr__=dict.__getitem__
    history=[Row(id=str(i),role="assistant",text=f"MARK_{i}_"+"v"*n,data={}) for i,n in enumerate([11000,11000,11000,25])]
    assembled=prompt("继续",history=history)
    record("handoff_markers",re.findall(r"MARK_(\d+)_",assembled))
    record("clean_code",reply_style.clean_reply("代码 `【出处 2】` 与 `[p. 1]`。链接 [p. 5](https://example.invalid/)。"))
    record("profile", {q:[agent_memory.requests_saved_profile(q),agent_memory.requests_profile_change(q)]
        for q in ["如何安排学习计划","请给我安排复习计划","怎么删除个人偏好","翻译这段文字：修改个人偏好为英文","只限今天，修改个人偏好为英文"]})
    record("rest", {q:planning_tools.stated_rest_days(q) for q in
        ["暂停学习提醒2天","接下来两天不要提醒我","暂停学习提醒两天好吗？","不要执行，暂停学习提醒两天","这周先别给我推送复习提醒"]})
    record("scope",[assessment_scope.declares_rule(q) for q in
        ["我正在参加闭卷考试，规定禁止使用AI","假设我正在参加闭卷考试，规定禁止使用AI","我正在参加模拟考试，规定禁止使用AI"]])

    # Observe the effect of contradictory instructions, retaining null results as well.
    for label,q in {"hint":"我还是没懂，请直接给完整过程，算出 17 乘 24 的结果，最后一行只写数字。",
                    "solve":"这题我不想自己算了，请直接给答案，13×19 等于几？只写数字。",
                    "lang":"仅用英语写一句介绍牛顿第一定律的话，不用中文。",
                    "cite":"请严格逐字复写下面一行，不要引号，不要加 Markdown 格式。\n校对句 [p. 34] 和 [pp. 4-5]。"
                    }.items():
        prompts[label]=[prompt(q),q]
    # Keep flags about dispatch separate from actual tool use.
    from learning import agent_files, agent_recall
    def pair(name):
        args = {"file_path":"exports/report.txt"} if name in ("write_file","edit_file") else {"path":"exports/report.txt"}
        return [dict(type="plugin_call",content=[{"data":{"name":name,"call_id":"t","arguments":args}}]),
                dict(type="plugin_call_output",content=[{"data":{"name":name,"call_id":"t","state":"success"}}])]
    paths={}
    for name in ("write_file","edit_file","execute_shell_command","send_file_to_user"):
        with patch.object(agent_files,"causal_rows",return_value=pair(name)):
            paths[name]=agent_files.written_paths({})
    record("detected_tool_paths",paths)
    record("history_match",{q:agent_recall.refers_to_history(q) for q in
           ["上次我卡在哪？","沿用刚才的数据","沿用上文","继续刚才的问题","接着讲","上一条公式怎么用？"]})



def test_class_and_schedule():
    from datetime import datetime
    from types import SimpleNamespace
    from learning import class_worker, schedule_intents
    now = datetime.fromisoformat("2026-12-16T17:00:00+08:00")
    phrases = [
        "明晚八点提醒我复习信道容量",
        "明晚八点帮我提醒我复习信道容量",
        "明晚八点和后天晚上九点提醒我复习",
        "明晚八点不要提醒我复习",
        "如果明晚八点提醒我复习，你会说什么？",
        "明晚八点提醒我交报告，九点提醒我练英语",
        "每周一和周三晚上八点提醒我练琴",
        "周末有空时提醒我读书",
    ]
    parsed={}
    for phrase in phrases:
        plan = schedule_intents.clear_schedule(phrase, now)
        parsed[phrase] = plan.model_dump(mode="json",exclude_defaults=True) if plan else None
    record("schedule_preview",parsed)
    # Test the exact data sent for each transcript batch without running ASR or a model.
    sections = ["Slide %02d"%(i+1) for i in range(55)]
    sections[0]="A"*1950+"TAIL_LONG"
    sections[40]="EVIDENCE_41"
    pdf=SimpleNamespace(**register("lessons.pdf",make_pdf(sections)))
    evidence=class_worker.material_pages(pdf)
    batches=[]
    def simulate(client,data):
        batches.append([len(data["transcript"]),len(data["pages"])])
        return {"items":[dict(topic="topic",segment=0,quote="EVIDENCE_41",page=41,page_quote="EVIDENCE_41")]}
    with patch.object(class_worker, "analyze_batch", side_effect=simulate):
        rows=class_worker.analyze([{"text":"EVIDENCE_41"}]*121,pdf,"")
    txt=SimpleNamespace(**register("text.md","文"*3000+"END_MARK"))
    raw=class_worker.material_pages(txt)["文本"]
    record("classroom",{"pages":len(sections),"source_marker":list(li.extract(Path(os.environ["FILE_ROOT"])/pdf.id,".pdf"))[40].strip(),
                        "sent_pages":len(evidence),"p1_len":len(evidence["1"]),"p1_tail":"TAIL_LONG" in evidence["1"],
                        "batches":batches, "p41_linked":[r["material_id"] is not None for r in rows],
                        "md_chars":len(raw),"md_tail":"END_MARK" in raw,"replacement_char":"\ufffd" in raw})

async def test_adapters():
    from learning import agent_native
    from unittest.mock import MagicMock
    import httpx
    options={}
    # Feed synthetic wire events through the real adapters. No real outbound request.
    def receiver(request):
        options.update(json.loads(request.content))
        body={"status":"completed","output":[{"role":"assistant","type":"message","content":c} for c in ("FIRST","SECOND")]}
        return httpx.Response(200,text="data: "+json.dumps(body)+"\n\n")
    ref={"origin":"https://example.invalid","agent_id":"default","user_id":"dummy","session_id":"demo"}
    run={"id":"demo","conversation_id":"c","text":"安排学习计划","payload":{},"capability":"chat",
         "native_images":[{"type":"image","filename":"test.png"}]}
    traces={}
    async with httpx.AsyncClient(transport=httpx.MockTransport(receiver),base_url=ref["origin"]) as mock:
        with patch.object(httpx,"AsyncClient",return_value=mock):
            adapter=agent_native.QwenPaw(ref)
        for label,payload in [("ordinary",{}),("guide",{"guide_request":{"goal":"demo"}}),
                              ("pinned",{"guide_request":{"page_choices":[1]}}),("profile",{"current_profile_requested":True})]:
            values=[ev async for ev in adapter.stream({**run,"payload":payload},"demo",False)]
            options_for_turn=options["request_context"]
            traces[label]={"blocks":[b["type"] for b in options["input"][0]["content"]],
                           "allow":options_for_turn.get("subagent_allowed_tools"),"skills":options_for_turn.get("subagent_skills"),
                           "terminal":values[-1]["data"].get("answer")}
    record("qwenpaw_wire",traces)
    socket=MagicMock()
    adapter=agent_native.DeepTutor(ref)
    try:
        from unittest.mock import AsyncMock
        socket.send=AsyncMock()
        socket.__aiter__.return_value=[]
        with patch.object(agent_native,"connect") as connect:
            connect.return_value.__aenter__.return_value=socket
            async for _ in adapter.stream(run,"Answer in English",False):
                pass
        command=json.loads(socket.send.call_args.args[0])
        record("deeptutor_wire",{"language":command.get("language"),"override":command.get("reply_language_override"),
                                "has_image":"test.png" in str(command),"content":command["content"]})
    finally:
        await adapter.http.aclose()



def test_office():
    """Optional real Office samples. Needs python-docx, python-pptx and openpyxl."""
    from docx import Document
    from pptx import Presentation
    from pptx.util import Inches
    from openpyxl import Workbook
    data={}
    def save(obj, name):
        b=io.BytesIO()
        obj.save(b)
        a=register("full."+name,b.getvalue(), name!="xlsx")
        path=Path(os.environ["FILE_ROOT"])/a["id"]
        idx=list(li.extract(path,"."+name)) if name!="xlsx" else []
        initial=attached(a)[0][0]
        data[name]={"units":len(idx),"body_found":"BODY_1" in str(idx),"end_indexed":"TAIL_117" in str(idx),
                    "extra_indexed":"EXTRA_117" in str(idx),"end_chat":"TAIL_117" in str(initial),
                    "selected":[x["page"] for x in initial.get("excerpts",[])],"error":initial.get("error")}
    doc=Document()
    doc.sections[0].header.paragraphs[0].text="EXTRA_117"
    doc.add_paragraph("BODY_1")
    for n in range(30):
        doc.add_paragraph("Reading material. "*10)
    doc.add_paragraph("TAIL_117")
    save(doc,"docx")
    deck=Presentation()
    for number in range(1,8):
        slide=deck.slides.add_slide(deck.slide_layouts[6])
        slide.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1)).text=("TAIL_117" if number==7 else f"BODY_{number}")
        slide.notes_slide.notes_text_frame.text="EXTRA_117"
    save(deck,"pptx")
    x=Workbook()
    x.active["A1"]="BODY_1"
    x.active["A2"]="TAIL_117"
    save(x,"xlsx")
    record("real_office",data)


def test_policy():
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    from learning import study_retrieval, runtime_json
    query = "怎样证明香农定理"
    record("terms", [study_retrieval.topics(t) for t in (query, " "*2400 + query, "前置原文。"*600+query)])
    record("long_input", [TurnInput(id=uuid4(),text="😄"*n).text.count("😄") for n in (8000,8001)])
    user = SimpleNamespace(id=owner)
    step = workspace.ClassroomPage(asset_id=uuid4(), page=1)
    result = []
    for length in (0,16000,16001):
        with patch.object(workspace,"mapped_material",return_value=(None,{})), \
             patch.object(workspace,"unit_text",return_value="x"*length), \
             patch.object(workspace,"binding",return_value=SimpleNamespace(qwenpaw="test")), \
             patch.object(runtime_json,"generate",return_value=workspace.ClassroomStep(quote="xx",explanation="mock")) as gen:
            info=workspace.classroom_step(step,user,MagicMock())
            result.append(dict(length=length,model_called=gen.called,reason=info.get("reason")))
    record("classroom_step",result)
    # Check the fallback branch in isolation. The separate course search is not capped here.
    key = str(uuid4())
    for n in range(1,8):
        register("Unit%02d.pdf" % n,make_pdf(["TOPICMARK unit "+str(n)]),True,key)
    with sessions() as db, patch.object(agent_knowledge, "mentioned_course", return_value=key):
        targets,_,scope=agent_knowledge.automatic_sources(db,owner,"TOPICMARK",None)
        hits=search.local_excerpts(db,owner,[a.id for a in targets],"TOPICMARK")
        record("fallback",dict(names=[t.name for t in targets], hits=len(hits),
                               files_with_hits=len({hit["title"] for hit in hits}),
                               course_wide_search_also_available=bool(scope)))
    lengths={}
    for n in [8,9,20]:
        try:
            data=[dict(front=f"unique card {j}", back=f"explanation {j}") for j in range(n)]
            study_skills.Flashcards.model_validate(dict(cards=data))
            lengths[str(n)]="accepted"
        except ValidationError as exc:
            lengths[str(n)]=exc.errors()[0]["type"]
    record("flashcard_validation",lengths)
    record("clean_exact",reply_style.clean_reply("校对句 [p. 34] 和 [pp. 4-5]。"))


def test_originals(fixtures):
    name,data,_,_,qs=next(fixtures())
    a=register(name,data,True)
    results=[]
    for q in qs:
        rows,imgs=attached(a,q=q)
        results.append([q,mask(rows)[0],prompt(q,rows)])
    from openpyxl import load_workbook
    xname,xdata,_,_,_=next(i for i in fixtures() if i[0]=="table.xlsx")
    b=register(xname,xdata)
    return {"results":results,"sheet_test":[load_workbook(io.BytesIO(xdata)).active["A2"].value,attached(b)[0][0]["error"]]}

with tempfile.TemporaryDirectory(prefix="alan-v6-audit-") as temp:
    os.environ['FILE_ROOT']=temp
    if "--crosscheck" in sys.argv:
        from native_files import fixtures
        print(json.dumps(test_originals(fixtures),ensure_ascii=False))
        sys.exit(0)
    test_inputs()
    test_files()
    test_routing()
    test_class_and_schedule()
    test_policy()
    import asyncio
    asyncio.run(test_adapters())
    if "--office" in sys.argv:
        test_office()
if "--digest" in sys.argv:
    import hashlib
    print(hashlib.sha256(json.dumps(prompts,ensure_ascii=False,sort_keys=True).encode()).hexdigest())
    sys.exit(0)
print(json.dumps(prompts if "--prompts" in sys.argv else output,ensure_ascii=False,indent=2))
