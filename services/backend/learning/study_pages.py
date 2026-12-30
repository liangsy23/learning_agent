"""A student can find a page and study from that exact result in chat.

Only server-issued coordinates and a digest are durable. Reading a conversation
and acting on a page both require a live match with the student's library.
"""
import hashlib
import re
import time
from uuid import UUID

from fastapi import HTTPException
import sqlalchemy as sa

from .advice_policy import settings
from .agent_schema import conversations, messages
from .classroom_schema import courses
from .course_match import infer_course, matches
from .db import Asset
from .learning_intent import enabled, explicit_capability, explicit_skill, instruction
from .library_index import ready
from .library_schema import documents, pages
from .study_progress import course_map, restricted
from .study_retrieval import retrieve, topics

LOCATE = re.compile(
    r"(?:哪|那)(?:个|一|几)?(?:页|张幻灯片|份(?:讲义|课件|资料|ppt|文件)|节课件)"
    r"|第几(?:页|张(?:幻灯片|ppt)?)|(?:找|查|定位|打开|翻到|搜|告诉|给个|标出).{0,65}(?:原页|页码|原文|出处|那一段)"
    r"|(?:课件|讲义|资料|ppt).{0,36}(?:哪儿|哪里|第几页|在哪)"
    r"|(?:出自|出处|页码)(?:是|在|呢|哪|[?？])", re.I)
ASK_SCOPE = re.compile(r"(?:考试|考核|复习|期末|期中|考查)范围|考试说明|老师划的范围")
OTHER_TASK = re.compile(
    r"为什么|推导一下|举例|解释一下|讲讲|讲解|总结|替我|帮我准备|带我复习|帮我复习|"
    r"整理|怎么做|帮我做|复习计划|做计划|保存|发给|翻译|假如|假设|如果|不要|不用|别帮|先别|不需要|"
    r"笔记里|录音里|网页|联网|网盘|图书馆|顺便|然后|再帮|并且|"
    r"(?:哪|那)(?:一|几|个)?页.{0,16}(?:讲|推导|说明|解释|分析|出题|考我|告诉|比较|对比|举个|算一算)")
MOVED = "那段原文已经变了或不在原来的课程里了，请重新找一次。"


def wants_pages(text):
    # “这次不考 X，帮我找考试范围” negates a topic, not the lookup.
    clean = instruction(text.replace("不考", "排除") if ASK_SCOPE.search(text) else text)
    if not clean and ASK_SCOPE.search(text) and re.fullmatch(r"(?:我记得)?老师说过?[^“”「」:：，,。]+[，,。](?:请|帮我).+", text):
        clean = instruction(re.split("[，,。]", text, maxsplit=1)[1])
    if not clean or len(text) > 360 or OTHER_TASK.search(text) or explicit_capability(text) or explicit_skill(text):
        return False
    if re.search(r"\.(?:csv|pptx?|pdf|docx?|md|txt)\b|《[^》]+》", text, re.I):
        return False
    from .study_evidence import exercise_request
    return bool(exercise_request(clean) or LOCATE.search(clean) or (ASK_SCOPE.search(clean) and re.search(
        r"是什么|有哪些|包括什么|在哪里|找|查|看看|原文|哪几章|划了什么", text)))


def reference(cid, aid, page):
    raw = page["excerpt"]
    return dict(course_id=cid, asset_id=aid, page=page["page"], start=page["start"],
                size=len(raw), digest=hashlib.sha256(raw.encode()).hexdigest())


def may_lookup(text, source, lookup):
    """Ordinary questions can cite excerpts without starting a study activity."""
    from .library_search import requested_page
    from .study_upload import requires_file
    return (enabled("STUDY_AUTO") and len(text) <= 1200 and not requested_page(text)
            and bool(source or lookup.get("asset_id") or requires_file(text))
            and not re.search(r"整本|全书|整份|所有(?:文件|资料|课件)|汇总|课表|提醒|安排|考试范围", text))


def question_refs(db, run):
    """Restrict the initial read to the course or named asset resolved at submit.
    Only identities and digests travel with the job, never a second raw copy.
    """
    p, owner = run["payload"], run["owner"]
    scope = p["page_lookup"]
    cid = scope["course_id"]
    if p.get("assessment_rule") or restricted(db, owner, int(time.time())):
        return []
    name = db.scalar(sa.select(courses.c.name).where(courses.c.id == cid, courses.c.owner == owner))
    if not name:
        return []
    text = run["text"]
    target = scope.get("asset_id")
    if target:
        filename = db.scalar(sa.select(Asset.name).where(Asset.id == target, Asset.owner == owner,
                            Asset.course_id == cid, ~Asset.internal_snapshot))
        if not filename:
            return []
        text = text.replace(filename, " ").replace(filename.rsplit(".", 1)[0], " ")
    terms = topics(text, name)
    if not terms:
        return []
    results = retrieve(db, owner, cid, text, terms=terms, include_scope=False, target=target)
    refs = []
    for doc in results:
        page = doc["pages"][0]
        marks = terms
        if doc["role"] != "topic":
            from .study_retrieval import shared_phrases
            if doc["role"] != "related" or not (marks := shared_phrases(terms, page["excerpt"])):
                continue
        refs.append({**reference(cid, doc["_id"], page), "role": "topic", "marks": marks[:4]})
        if len(refs) == 2:
            break
    return refs


def question_sources(db, run):
    from .study_decision import read_page
    refs = run["payload"].get("reference_pages")
    if not refs:
        return []
    if restricted(db, run["owner"], int(time.time())):
        raise HTTPException(409, "考核期间暂时不能引用原页。")
    sources = []
    for ref in refs:
        source = read_page(db, run["owner"], ref)
        if not source:
            raise HTTPException(409, MOVED)
        sources.append({k: source[k] for k in ("name", "course", "page", "quote", "ocr") if k in source})
    return sources


def locate(db, run, *, pin=None):
    owner, now = run.owner, int(time.time())
    if run.payload.get("assessment_rule") or restricted(db, owner, now):
        return "考核期间先独立完成，结束后再查原文。", {}
    catalog = course_map(db, owner, now, settings(db, owner).timezone)
    named = matches(catalog, run.text)
    pinned = pin or (run.payload.get("source") or {}).get("course_id")
    cid = pinned or infer_course(catalog, run.text)
    if pinned and pinned not in catalog:
        return MOVED, {}
    if (named and not cid) or (pinned and named and pinned not in named):
        options = [f"{v['course']}（{v['term']}）" for k, v in catalog.items() if k in named or k == pinned]
        return "想查哪门课的原页？" + "、".join(options[:5]), {}
    scope = bool(ASK_SCOPE.search(run.text))
    name = catalog[cid]["course"] if cid else ""
    if scope and not cid:
        return "想查哪门课的考试范围？告诉我课程名就行。", {}
    if not scope and not topics(run.text, name):
        return "想找哪个知识点？发一两个关键词就行。", {}
    found = retrieve(db, owner, cid, run.text, course_name=name, include_scope=scope,
                     terms=[] if scope else None, limit=4)
    role = "scope" if scope else "topic"
    selected = [d for d in found if d["role"] == role]
    if not selected:
        if cid:
            from .study_tools import inventory
            total = inventory(db, owner, cid)
            if total.get("scanning") or total.get("indexing"):
                waiting = (f"还有 {total['pages_left']} 页在做文字识别" if total.get("scanning") else
                           f"还有 {total['indexing']} 份文件在读取")
                return (f"《{name}》的可读部分暂时没找到，{waiting}。找到后会补在这条消息里。", {"page_wait": cid})
            if not total["readable"]:
                if total.get("failed"):
                    return f"《{name}》有 {total['failed']} 份资料没能转换，暂时没有可查的正文。可以发一张原页截图。", {}
                if total["files"]:
                    return f"《{name}》有 {total['files']} 份资料，暂时没读到正文。可以发一张原页截图。", {}
                return f"《{name}》还没有课件，可以把资料发到这里。", {}
            if total.get("failed"):
                return f"《{name}》的可读部分暂时没找到。另有 {total['failed']} 份文件未能转换，可以发原页截图。", {}
            if scope:
                return f"没在《{name}》的可读资料里找到明确的本次范围。可以发老师通知的截图，我不会把往年范围当成这次的。", {}
        return "可读资料里没找到能确认的原页。换一个讲义上的关键词，或者发一张截图。", {}
    # Allow a student who forgot the course to see clearly labeled alternatives.
    course_ids = dict(db.execute(sa.select(Asset.id, Asset.course_id).where(
        Asset.owner == owner, ~Asset.internal_snapshot, Asset.id.in_([d["_id"] for d in selected]))).all())
    marks = ["只考", "不考", "考试范围"] if scope else topics(run.text, name)
    refs, seen = [], set()
    for d in selected:
        key = d["_id"]
        current = course_ids.get(key)
        if current not in catalog or (cid and current != cid) or key in seen:
            continue
        seen.add(key)
        refs.append({**reference(current, key, d["pages"][0]), "role": role, "marks": marks[:4]})
        if len(refs) == 3:
            break
    if not refs:
        return MOVED, {}
    label = ("这段原文提到了范围，请核对学期和考试名称。" if scope else
             "找到了，最相关的是这一页。" if len(refs) == 1 else "这几处都提到了，最相关的放在前面。")
    return label, {"study_pages": refs}


def projections(db, owner, items, now):
    """One bounded join for all the visible messages, never one query per card."""
    requests, grouped = [], {}
    for message in items:
        recall = message.data.get("guide_recall_ref")
        refs = [recall] if recall else message.data.get("study_pages") or message.data.get("reference_pages", [])
        for index, ref in enumerate(refs):
            requests.append((message.id, index, ref))
            grouped.setdefault(message.id, []).append({"unavailable": True})
    if not requests or restricted(db, owner, now):
        return grouped
    spans = sa.values(sa.column("n", sa.Integer), sa.column("aid", sa.String),
        sa.column("cid", sa.String), sa.column("number", sa.Integer), sa.column("pos", sa.Integer),
        sa.column("length", sa.Integer), name="spans").data([
            (i, r["asset_id"], r["course_id"], r["page"], r["start"], min(r["size"], 520))
            for i, (_, _, r) in enumerate(requests)])
    p, s = pages.c, spans.c
    query = sa.select(s.n, Asset.name, courses.c.name.label("course"), p.ocr,
            sa.func.substr(p.body, s.pos, s.length).label("quote")).select_from(spans).join(
        Asset, sa.and_(Asset.id == s.aid, Asset.course_id.is_not_distinct_from(s.cid))).outerjoin(
        courses, courses.c.id == Asset.course_id).join(documents, documents.c.asset_id == Asset.id).join(
        pages, sa.and_(p.asset_id == Asset.id, p.page == s.number)).where(
        Asset.owner == owner, ~Asset.internal_snapshot, (courses.c.owner == owner) | Asset.course_id.is_(None), ready())
    for row in db.execute(query):
        mid, index, ref = requests[row.n]
        if hashlib.sha256(row.quote.encode()).hexdigest() != ref["digest"]:
            continue
        grouped[mid][index] = dict(index=index, course_id=ref["course_id"], course=row.course or "我的资料",
            asset_id=ref["asset_id"], name=row.name, page=ref["page"], quote=row.quote, role=ref["role"],
            marks=ref.get("marks", []), ocr=row.ocr)
        value = grouped[mid][index]
        if ref.get("preview"):
            value["preview"] = True
        if ref.get("rect"):
            value.update(selection={"kind":"region","rects":[ref["rect"]]},rotation=ref.get("rotation",0))
    return grouped


def _guide(ref, action, focus):
    if action == "review":
        # A range notice cannot stand in for a teaching page.
        return {"guide_request": dict(course_id=ref["course_id"], source_only=True,
                                      mode="begin", brief=True, scope_ref=ref)}
    mode = {"quiz": "test", "worked": "worked", "layers": "explain"}.get(action, "begin")
    return dict(guide_request=dict(mode=mode, course_id=ref["course_id"], brief=True, source_only=True),
                guide_step=dict(skill=action, focus=focus, source=ref))


def _short_action(text):
    """A new subject, multiple questions or a second task stay with the agent."""
    compact = re.sub(r"[，,、\s。！!]", "", text)
    compact = re.sub(r"^(?:好的?|行|嗯)?(?:那就|那|接着|现在|继续)?(?:请|帮我|给我|你)?", "", compact)
    compact = re.sub(r"(?:吧|看看|试试|就行)$", "", compact)
    for kind, pattern in (
        ("quiz", r"(?:考考?我|测测?我|出道题|出一道题|来道题|来一道题|出题)(?:一道|一下|一题)?"),
        ("worked", r"(?:举|看|来|讲)(?:一?个例子|一?道例题)"),
        ("layers", r"(?:再)?(?:讲讲|讲一下|解释下|解释一下|解释|没听懂|没看懂|换个说法)"),
        ("graph", r"(?:画|做|生成|整理成|画成)(?:一?[张个幅])?(?:知识图谱|概念图|图谱)"),
        ("review", r"(?:就)?按(?:这|这个|刚才的)(?:考试)?范围(?:带我)?复习"),
    ):
        if re.fullmatch(pattern, compact):
            return kind
    return None


def selected(db, owner, conversation, body, hint):
    """A tap or an unambiguous follow-up may reuse ONLY a visible local result."""
    from .study_decision import read_page
    if not enabled("STUDY_GUIDE") or not enabled("STUDY_AUTO") or not enabled("STUDY_SKILLS"):
        if hint:
            raise HTTPException(409, "根据原页学习暂时关闭了。")
        return None
    query = sa.select(messages.c.data, messages.c.role).join(
        conversations, messages.c.conversation_id == conversations.c.id).where(
        messages.c.conversation_id == str(conversation), conversations.c.owner == owner,
        ~conversations.c.archived)
    if hint:
        if (set(hint) != {"page_run", "page_index", "page_action"} or
                type(hint["page_index"]) is not int or not 0 <= hint["page_index"] < 3 or
                hint["page_action"] not in ("quiz", "layers", "worked", "graph", "review") or
                body.note_id or body.attachment_ids or body.knowledge_ids or body.research_from or
                body.mastery_answer or body.mastery_skip or
                (body.source and (body.source.asset_id or body.source.recording_id))):
            raise HTTPException(422, "请从找到的那一页继续。")
        try:
            anchor = str(UUID(str(hint["page_run"])))
        except ValueError as exc:
            raise HTTPException(422, "请从原页卡片继续。") from exc
        query = query.where(messages.c.run_id == anchor, messages.c.role == "assistant")
        action, index = hint["page_action"], hint["page_index"]
    else:
        text = instruction(body.text)
        if not text or len(text) > 76:
            return None
        page = re.search(r"(?:就|只)?(?:按|从|根据|用)?第\s*([1-9]\d{0,4})\s*页", text)
        short = _short_action(text[:page.start()] + text[page.end():] if page else text)
        if not short and (page or not re.search(r"这页|这一页|那一页|刚[才找].{0,5}那页|这段原文", text)):
            return None
        action = short or explicit_skill(text)
        if not action and re.search(r"考考?我|测测?我|出一?道题|出题", text):
            action = "quiz"
        if not action and re.search(r"讲讲|讲解|解释|没看懂", text):
            action = "layers"
        if (action not in ("quiz", "layers", "worked", "graph", "review") or
                (not short and re.search(r"多道|[两二三四五六七八九十0-9]+道|(?:再|然后|并|顺便).{0,6}(?:出|考|画|讲)", text))):
            return None
        index = 0
    last = db.execute(query.order_by(messages.c.ordinal.desc()).limit(1)).first()
    data = last.data if last and last.role == "assistant" else {}
    refs = data.get("study_pages") or data.get("reference_pages", [])
    if not hint:
        if page:
            refs = [r for r in refs if r["page"] == int(page[1])]
        if not refs:
            return None
        if len(refs) > 1 and (page or not short or len({r["course_id"] for r in refs}) != 1):
            return {"material_clarification": "上面找到了几处原文。点开想学的那一处，选下面的学习方式就能继续。"}
    if index >= len(refs):
        raise HTTPException(409, MOVED)
    ref = refs[index]
    if bool(action == "review") != (ref["role"] == "scope"):
        if not hint:
            return None
        raise HTTPException(422, "请从讲义正文选择学习方式。")
    if restricted(db, owner, int(time.time())):
        return {"study_action": {"kind": "guide", "op": "restricted"}}
    if body.source and body.source.course_id and str(body.source.course_id) != ref["course_id"]:
        if not hint:
            return None
        raise HTTPException(409, "当前所选课程和这份资料不同，请回到原资料。")
    if action == "quiz" and not enabled("STUDY_QUIZ"):
        raise HTTPException(409, "出题暂时关闭了。")
    keys = [{k: v for k, v in item.items() if k not in ("role", "marks")} for item in
            ([ref] if hint else refs)]
    if not all(read_page(db, owner, item) for item in keys):
        raise HTTPException(409, MOVED)
    if not keys[0]["course_id"]:
        return {"library_origin": dict(asset_id=keys[0]["asset_id"], page=keys[0]["page"])}
    fields = _guide(keys[0], action, body.text[:140])
    if len(keys) > 1:
        # QwenPaw may choose among the passages the last answer actually used.
        fields.pop("guide_step", None)
        fields["guide_request"].update(page_choices=keys, page_skill=action)
    return fields


def preview_keys(row):
    """Only stable references issued on this active turn, never native output."""
    p = row.payload
    if (row.state not in ("running", "recovering") or row.cancel_requested or
            p.get("assessment_rule") or p.get("practice")):
        return []
    if p.get("reference_pages"):
        return [(item, "lesson") for item in p["reference_pages"]]
    if not p.get("guide_request"):
        return []
    step = p.get("guide_step", {})
    candidates = p.get("guide_pages", {})
    chosen = [(step.get("source"), "lesson"), (step.get("support"), "scope")]
    if not step:
        chosen = [(candidates.get(tag), role) for role, tag in p.get("guide_preview", {}).items()]
    return [(item, role) for item, role in chosen if item and item.get("digest")]


def reading_now(db, owner, keys):
    """No quiz, quote, digest or explanation enters an unsolicited preview."""
    from .study_decision import read_page
    if not keys or restricted(db, owner, int(time.time())):
        return []
    result = []
    for ref, role in keys[:2]:
        if source := read_page(db, owner, ref):
            result.append(dict(role=role, ocr=bool(source.get("ocr")), **{k: source[k] for k in
                ("course", "course_id", "asset_id", "page", "name")}))
    return sorted(result, key=lambda x: x["role"] == "scope")


def direct_choice(text, name, doc):
    """A local decision may only execute an explicit skill on a clear lesson.
    Ambiguous or exploratory goals still go to the agent with the shortlist.
    """
    from .library_index import normalize
    from .study_retrieval import TOC
    if re.search(r"上次|之前|做错|错题|薄弱|最近|不考|排除|(?:不|别)(?:用|按)|老师说|"
                 r"比较|区别|对比|分别|综合|多个|整门|整本|整份|全书|第.{1,5}页|《|以下|[:：]\s*\S", text):
        return False
    quote = normalize(doc["quote"]).casefold()
    if doc.get("ocr") or len(quote) < 30 or TOC.search(quote) or "〔不清〕" in quote:
        return False
    words = [w for w in topics(text, name) if w not in (
        "判别", "定义", "公式", "计算", "推导", "条件", "证明", "原理", "应用", "一道")]
    # A topic split by a conjunction or a modifier may appear in separate
    # parts of the page. Do not accept an isolated generic noun as a match.
    required = [w for w in words if not any(part in w and part != w for part in words)]
    if not required or not all(w in quote for w in required):
        return False
    letters = re.findall(r"(?<![a-zA-Z])[A-Z](?![a-zA-Z])", text)
    return all(char.casefold() in quote for char in letters)


def fast_step(db, run):
    """The student already chose 'test me first' or 'show one example'."""
    from .study_decision import read_page
    from .study_retrieval import EXCLUDE
    p = run["payload"]
    req = p["guide_request"]
    if (not req.get("brief") or req["mode"] not in ("test", "worked") or
            req.get("previous") or req.get("original") or req.get("target_asset") or req.get("page_choices") or
            p.get("assessment_rule") or p.get("guide_step") or not req.get("course_id")):
        return None
    issued, preview = p.get("guide_pages", {}), p.get("guide_preview", {})
    ref = issued.get(preview.get("lesson"))
    source = ref and read_page(db, run["owner"], ref)
    if not source or not direct_choice(run["text"], source["course"], source):
        return None
    step = dict(skill="quiz" if req["mode"] == "test" else "worked",
                source=ref, focus=run["text"][:140])
    if scope := issued.get(preview.get("scope")):
        support = read_page(db, run["owner"], scope)
        if not support or support["course_id"] != ref["course_id"] or support.get("ocr"):
            return None
        included = EXCLUDE.split(support["quote"], 1)[0]
        if not any(w in included for w in topics(run["text"], source["course"]) if len(w) >= 3):
            return None
        step["support"] = scope
    return step


def explicit_page_skill(db, owner, body, kind):
    """Use the ordinary verified study runner when the request names a topic,
    a course and a specific kind of activity. A keyword cannot pick a course.
    """
    from .study_upload import requires_file
    if (kind in ("lab", "review") or not enabled("STUDY_GUIDE") or not requires_file(body.text)
            or body.note_id or body.attachment_ids or body.knowledge_ids or
            body.source and (body.source.asset_id or body.source.recording_id) or
            re.search(r"\.(?:pdf|pptx?|txt|docx|md)\b|《|以下|[：:]", body.text, re.I)):
        return None
    now = int(time.time())
    if restricted(db, owner, now):
        return None
    catalog = course_map(db, owner, now, settings(db, owner).timezone)
    cid = str(body.source.course_id) if body.source and body.source.course_id else infer_course(catalog, body.text)
    if cid not in catalog or (names := matches(catalog, body.text)) and names != {cid}:
        return None
    name = catalog[cid]["course"]
    found = retrieve(db, owner, cid, body.text, course_name=name, include_scope=False)
    if not found or found[0]["role"] != "topic":
        return None
    lesson = found[0]
    page = lesson["pages"][0]
    if not direct_choice(body.text, name, {"quote": page["excerpt"], "ocr": page.get("ocr")}):
        return None
    return _guide(reference(cid, lesson["_id"], page), kind, body.text[:140])
