"""Reconnect a visual question with personal notes. A conversation alone never proves a homework error."""
import os
import re
import time
from pathlib import Path

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from . import workspace as ws, workspace_context as context
from .agent_schema import messages
from .classroom_schema import courses, terms
from .db import Asset, Binding
from .study_evidence import compact, generate, terms_of
from .study_progress import restricted
from .workspace_schema import notes


def intent(db, cid, body):
    if (body.capability != "chat" or body.engine != "qwenpaw" or body.attachment_ids or body.knowledge_ids
            or body.note_id or body.method_state or body.line_state or body.method in {"exam","socratic"}
            or body.config.get("study") or body.config.get("speaking_practice")
            or re.search(r"不要|先别|不用|不想|无需|假设|翻译|(?:别|不)看|仅用|只看|不查|别查|别搜|别翻", body.text)):
        return
    old = re.search(r"以前|之前|上次|上学期|原来|我记得|从前|过去|我.{0,5}笔记|旧笔记|学过|记错", body.text)
    if not old:
        return
    if not body.workspace_ref and re.search(r"作业|做题|做过.{0,6}题|习题|错题", body.text):
        last = select(messages).where(messages.c.conversation_id == str(cid), messages.c.role == "assistant")
        if body.quoted_message_id:
            last = last.where(messages.c.id == str(body.quoted_message_id))
        previous = db.execute(last.order_by(messages.c.ordinal.desc()).limit(1)).mappings().first()
        if previous and previous.data.get("comparison") and not (body.source and
                body.source.asset_id and str(body.source.asset_id) != previous.data["comparison"].get("asset_id")):
            return {"homework": previous.id}
    if (body.workspace_ref and not body.quoted_message_id and
            re.search(r"笔记|记错|不[大太]?一样|不是这|好像|不同|区别|差别|相反|矛盾|对照|比较|搞混|记反|写[过错]|对不上",body.text)):
        return {"page": True}


class Topic(BaseModel):
    subject: str = Field(min_length=1, max_length=90)
    keywords: list[str] = Field(max_length=12)
    explanation: str = Field(max_length=700)


class Comparison(BaseModel):
    index: int
    quote: str = Field(max_length=350)
    answer: str = Field(max_length=2400)
    old_label: str = Field(max_length=70)
    new_label: str = Field(max_length=70)


def vocab(subject, keywords):
    return list(dict.fromkeys([compact(w) for w in [subject,*keywords] if 2 <= len(w) <= 40]
                              + terms_of(subject)))[:36]


def score(text, words):
    value = compact(text)
    return sum(min(len(w),10)**1.4 for w in words if w in value)


def passage(text, words, width=1450):
    """Keep the formula and its neighbours, rather than assuming a note starts at the target."""
    if len(text) <= width:
        return text
    positions = [max(0,i-width//3) for w in words if (i:=text.lower().find(w))>=0] or [0]
    return max((text[i:i+width] for i in positions),key=lambda s:score(s,words))


def available_notes(db, owner, words):
    """Rank locally. Avoid sending the entire notebook inventory or unrelated courses to the model."""
    results = []
    catalog = {r.id:(r.name,r.term) for r in db.execute(select(courses.c.id,courses.c.name,terms.c.name.label("term"))
        .join(terms,terms.c.id==courses.c.term_id).where(courses.c.owner==owner,terms.c.owner==owner))}
    for item in ws.note_list(db,owner):
        course, term = catalog.get(item["source"].get("course_id"),("",""))
        points = score(item["title"],words)*2 + score(item["excerpt"],words) + score(course,words)*0.3
        if points >= 3:
            results.append((points, item, course, term))
    found = []
    for _, item, course, term in sorted(results,key=lambda t:-t[0])[:8]:
        try:
            doc = ws.upstream("GET",ws.document_url(ws.lookup(db,owner,item["id"])))
        except HTTPException as exc:
            if exc.status_code==404:
                continue
            raise
        section = passage(doc["content"],words)
        weight = score(doc["title"]+" "+section,words)
        if weight>=3:
            found.append((weight,dict(id=item["id"],title=doc["title"],course=course,term=term,
                         revision=doc["revision"],section=section,content=doc["content"])))
    return [n for _,n in sorted(found,key=lambda t:-t[0])[:5]]


_IMAGE = re.compile(r"!\[[^\]]*\]\(/api/files/([0-9a-fA-F-]{36})/image\)")
_UNSAFE = re.compile(r"https?:|/api/|!\[|file://", re.I)


def image(db,owner,text,images):
    from .chat_attachments import _add_image, _fit_image
    from PIL import Image
    for aid in _IMAGE.findall(text)[:4]:
        if not db.scalar(select(Asset.id).where(Asset.id==aid,Asset.owner==owner)):
            continue
        try:
            jpeg = _fit_image(Path(os.environ["FILE_ROOT"])/aid, 850000)
        except (OSError,ValueError,Image.DecompressionBombError):
            continue
        _add_image(images,{},jpeg,"image/jpeg","note.jpg")
        return aid


def solve(db,run,origin):
    owner, p, text = run["owner"],run["payload"],run["text"]
    if p.get("assessment_rule") or restricted(db,owner,int(time.time())):
        return "当前考核期间不调阅旧笔记或作业。", None
    if p["compare"].get("homework"):
        return homework(db,run,origin)
    info = p["source_info"]
    course = db.scalar(select(courses.c.name).where(courses.c.id==info.get("course_id"),courses.c.owner==owner))
    images = list(run.get("native_images",[]))
    focus = {"问题":text,"当前课程":course,"当前文件":info["name"],"页码":info["page"],
             "图示":info.get("image_layout"),"文字":info.get("excerpt","")[:2500]}
    thinking = p.get("reasoning_effort")
    db.commit()
    topic = generate(origin,owner,
        "看当前资料，特别是提问位置。subject 简述要比对的具体知识点，keywords 写 4 至 8 个可在旧笔记中检索的短语，"
        "用学科术语、常见别称、变量含义，不要泛词。explanation 用三句话以内说明这张图或本页所用的记号、结论和判断方法。"
        "没有看到旧笔记，不可以猜学生的经历或断言学生记错。公式用 Markdown 数学格式。",
        focus,Topic,images=images,thinking=thinking)
    words = vocab(topic.subject,topic.keywords)
    candidates = available_notes(db,owner,words)
    absent = "这次没在你的笔记里找到能核对这一点的原文，暂时不能判断当时写得对不对。"
    baseline = absent + ("\n\n"+topic.explanation.strip() if not _UNSAFE.search(topic.explanation) else "")
    if not candidates:
        return baseline,None
    samples = []
    for i,n in enumerate(candidates,1):
        if len(images)<4:
            n["image_id"] = image(db,owner,n["section"],images)
        samples.append(dict(index=i,标题=n["title"],课程=n["course"],学期=n["term"],
                       片段=_IMAGE.sub("（图）",n["section"]),附图序号=len(images) if n.get("image_id") else None))
    db.commit()
    choice = generate(origin,owner,
        "学生在对照当下看到的内容与自己的笔记。第一张图若为课件，注意框选处。只有笔记片段能直接说明差异时，"
        "选最确切的一份，index 从 1 开始，quote 必须逐字连续照抄该笔记的一小段可核对的文字，不能自己换写公式。"
        "若仅术语接近、资料不足或可能指多份相互矛盾的笔记，index 填 0，其余留空。"
        "answer 先回应学生，再分别说清两边课程、符号、单位和换算，用一个简短数值例子检验。"
        "不要凭空猜学期、写作时间、错因及作业经历。公式用 Markdown 数学格式，不附链接。"
        "old_label 和 new_label 分别概括笔记和课件最关键的区别，使用普通文字，不用 LaTeX，每边至多 20 字。",
        {**focus,"笔记":samples,"学习帮助":p.get("help_level")},Comparison,images=images,thinking=thinking)
    if not 1<=choice.index<=len(candidates) or _UNSAFE.search(choice.answer) or not choice.answer.strip():
        return baseline,None
    n = candidates[choice.index-1]
    if len(compact(choice.quote))<4 or compact(choice.quote) not in compact(n["section"]):
        return baseline,None
    doc = ws.upstream("GET", ws.document_url(ws.lookup(db,owner,n["id"])))
    if doc["revision"] != n["revision"]:
        return "核对时笔记刚有改动，请用最新的内容再问一次。",None
    return choice.answer.strip(), dict(subject=topic.subject, note_id=n["id"],revision=n["revision"],title=n["title"],
             image_id=n.get("image_id"),old_course=n["course"],course=course or "",asset_id=info["asset_id"],
             old_label=choice.old_label,new_label=choice.new_label)


def homework(db,run,origin):
    from .note_additions import entries
    p, owner = run["payload"],run["owner"]
    prior = db.scalar(select(messages.c.data).where(messages.c.id==p["compare"]["homework"],
                      messages.c.conversation_id==run["conversation_id"],messages.c.role=="assistant"))
    last = (prior or {}).get("comparison") or {}
    absent = "能核对的是刚才讨论的两种写法。暂时没找到能证明你在作业里混用过的原稿或订正记录。你可以打开那页作业，圈一下当时的推导。"
    if not last or not last.get("subject"):
        return "没有找到可核对的原作业。",None
    words = vocab(last["subject"],[last["old_label"],last["new_label"]])
    candidates = []
    rows = db.execute(select(entries).where(entries.c.owner==owner,entries.c.state=="applied",
            entries.c.source["kind"].as_string()=="mistake").order_by(entries.c.created.desc())).mappings()
    for row in rows:
        if not row.source.get("image_id") or score(row.section,words)<4:
            continue
        candidates.append(row)
    images, snippets, verified = [], [], []
    for row in sorted(candidates,key=lambda r:-score(r.section,words))[:4]:
        try:
            doc = ws.upstream("GET",ws.document_url(ws.lookup(db,owner,row.note_id)))
        except HTTPException as exc:
            if exc.status_code==404:
                continue
            raise
        if row.section not in doc["content"] or not image(db,owner,row.section,images):
            continue
        verified.append((row,doc["revision"]))
        snippets.append({"index":len(verified),"作业":row.source.get("name"),"记录":_IMAGE.sub("",row.section)[:1900]})
    if not snippets:
        return absent,None
    db.commit()
    from .study_evidence import Hit
    choice = generate(origin,owner,
        "看原作答截图和对应订正记录。只有直接见到学生把这两种记号混用或出现学生问的特定错误，"
        "才能回答。index 是记录序号，quote 从订正记录里逐字引用错误位置，answer 简明解释原稿错在哪里。"
        "若只是相关或看不清则 index 为 0 其他留空，不要猜测。",
        {"学生问题":run["text"],"之前比较的内容":last["subject"],"记录":snippets},Hit,images=images)
    if 1<=choice.index<=len(verified) and choice.answer.strip() and not _UNSAFE.search(choice.answer):
        row,rev=verified[choice.index-1]
        if 4<=len(compact(choice.quote)) and compact(choice.quote) in compact(row.section):
            return choice.answer,dict(note_id=row.note_id,title=row.title,revision=rev,
                         image_id=row.source["image_id"],old_course="订正记录",old_label=row.source["name"])
    return absent,None


def publish(db,row,result):
    text, data = result
    if restricted(db,row.owner,int(time.time())):
        return "考核期间不能再查看这组对照。",{}
    if not data:
        return text,{}
    try:
        ws.lookup(db,row.owner,data["note_id"])
        if data.get("asset_id"):
            _, a = context.resolve_ref(db,row.owner,row.payload["workspace_ref"])
            if a.id!=data["asset_id"]:
                raise HTTPException(409)
    except HTTPException:
        return "其中一份资料已变化，请重新选择。",{}
    return text,{"comparison":data}


def project(db,owner,items):
    rows = [i for i in items if i["data"].get("comparison")]
    if not rows:
        return
    notes_live = set(db.scalars(select(notes.c.id).join(Binding,Binding.owner==notes.c.owner).where(
        notes.c.owner==owner,notes.c.origin==Binding.deeptutor,
        notes.c.id.in_([i["data"]["comparison"]["note_id"] for i in rows]))))
    images = set(db.scalars(select(Asset.id).where(Asset.owner==owner,
        Asset.id.in_([i["data"]["comparison"].get("image_id") for i in rows]))))
    hide = restricted(db,owner,int(time.time()))
    for item in rows:
        data = item["data"]
        ref = dict(data["comparison"])
        if hide or ref["note_id"] not in notes_live:
            data = dict(data)
            data.pop("comparison")
            item["data"]=data
            continue
        ref.pop("subject",None)
        if ref.get("image_id") not in images:
            ref.pop("image_id",None)
        source = (data.get("context") or {}).get("workspace")
        if source and ref.get("asset_id")==source["target"]["id"]:
            ref["page"]=source["target"]["page"]
            ref["name"]=source["title"]
            ref["course_id"]=data["context"]["source"].get("course_id")
            ref["selection"]=source.get("selection")
            ref["rotation"]=source.get("rotation",0)
        else:
            ref.pop("asset_id",None)
        item["data"]={**data,"comparison":ref}


def preview(db,owner,message):
    if not message or not message.data.get("comparison") or restricted(db,owner,int(time.time())):
        raise HTTPException(404,"暂无原图")
    snap = (message.data.get("context") or {}).get("workspace_ref")
    manifest, asset = context.resolve_ref(db,owner,snap)
    if asset.id!=message.data["comparison"].get("asset_id") or not asset.name.lower().endswith(".pdf"):
        raise HTTPException(404,"没有这份原页")
    return asset.id,manifest["target"]["page"]
