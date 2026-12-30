"""Study actions run under the same account, conversation and assessment as chat."""
import re
import time
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select

from . import practice, study
from .agent_schema import conversations, messages, runs
from .learning_intent import OTHER_TYPE, WORKED_SHORT, enabled, explicit_capability, explicit_skill, instruction, question_count
from .workspace import Source
from .workspace_schema import activities

TEXT_ANSWER = re.compile(r"提交\s*([0-9a-f]{8})\s*([a-d])(?:[ \n，,]+(.{1,2000}))?", re.I | re.S)
RECALL = re.compile(
    r"(?:刚才?|上次|上一?道|上个|上题|那道|刚刚|前一题|刚做).{0,14}"
    r"(?:选(?:的|了|啥|什么|哪|错)|答(?:的|了|啥|什么|哪|错)|作答|原话|理由|错(?:了|在|哪)|[为怎]什么.{0,6}错|为什么不对|哪.{0,4}错|为什么.{0,5}不对)"
    r"|我(?:到底)?选(?:了什么|了啥|的是哪)|(?:找回|看|复述).{0,8}(?:我的原答|我的作答)")
NO_SOLUTION = re.compile(r"原话|原答|只(?:要|说|看|告诉我)|(?:别|不要|不想|不用|不看|无需|不说).{0,6}(?:答案|解析|解释|讲|剧透)")
EXPLAIN = re.compile(r"为什么|为何|怎么|原因|错哪|哪.{0,5}错|错在|解释|解析|哪里不对")
RETRY = re.compile(r"(?:请|帮我)?(?:只)?补(?:上|齐)?(?:余下|剩下|没出好|缺少|缺)的?题[。！!]?")
AGAIN = re.compile(r"变式|换一题|再来|再出|上一题|刚才.{0,6}题")
REFER = re.compile(r"刚才|上面|这里|这[一段节页章个道题里份]|那[一段节页章个道题里份]|接着|继续|再来|再出|变式|就这")
PAPER = re.compile(r"卷|模考|考试|试卷")
ZERO = re.compile(r"一分(?:都|也)?没(?:拿|得)|[零0]\s*分|没拿到分|一分都没")


def as_source(info):
    fields = {k: info[k] for k in Source.model_fields if info.get(k) is not None}
    return Source.model_validate(fields) if fields else None


def action_for(text):
    match = TEXT_ANSWER.fullmatch(text)
    if match:
        return {"kind": "submit", "code": match[1].lower(), "choice": practice.CHOICES.index(match[2].upper()),
                "reason": match[3] or ""}
    if re.search(r"假如|如果|假设|翻译|转述|老师说|以下是|原文[:：]|[“「`]", text):
        return None
    if PAPER.search(text):
        if ZERO.search(text) and re.search(r"哪|原话|原答|列出|告诉我", text):
            return {"kind": "paper_zero"}
        return None
    if RECALL.search(text) and not re.search(r"我刚做了.{0,4}选择题", text):
        return {"kind": "recall", "explain": bool(EXPLAIN.search(text) and not NO_SOLUTION.search(text))}
    return None


def last_quiz(db, owner, source=None, course=None, *, submitted=False):
    query = select(activities).where(activities.c.owner == owner, activities.c.kind == "quiz")
    if source:
        for field in ("course_id", "asset_id", "recording_id", "note_id"):
            if source.get(field):
                query = query.where(activities.c.source[field].as_string() == str(source[field]))
    if course:
        query = query.where(activities.c.source["course_id"].as_string() == str(course))
    if submitted:
        query = query.where(activities.c.answered_at.is_not(None)).order_by(activities.c.answered_at.desc())
    return db.execute(query.order_by(activities.c.created.desc(), activities.c.id).limit(1)).mappings().first()


def previous_quiz(db, owner, conversation, run_id=None):
    query = select(runs, messages.c.data).join(messages, messages.c.run_id == runs.c.id).where(
        runs.c.owner == owner, runs.c.conversation_id == str(conversation),
        runs.c.state == "completed", messages.c.role == "assistant",
        messages.c.data["study_skill"].as_string() == "quiz")
    if run_id:
        query = query.where(runs.c.id == str(run_id))
    return db.execute(query.order_by(messages.c.ordinal.desc()).limit(1)).mappings().first()


def earlier_turn(db, owner, conversation):
    return db.execute(select(runs).where(runs.c.owner == owner,
        runs.c.conversation_id == str(conversation), runs.c.state == "completed")
        .order_by(runs.c.created.desc(), runs.c.id).limit(1)).mappings().first()


def inherit_material(body, payload):
    return body.model_copy(update={"source": as_source(payload.get("source") or {}),
        "note_id": payload.get("note_id"), "material_scope": payload.get("material_scope", "page"),
        "knowledge_ids": payload.get("knowledge_ids", []),
        "attachment_ids": [a["id"] for a in payload.get("attachments", [])]})


def same_place(body, source):
    if body.attachment_ids or body.knowledge_ids:
        return False
    if body.note_id and source.get("note_id") != str(body.note_id):
        return False
    if not body.source:
        return True
    for field in ("course_id", "asset_id", "recording_id"):
        value = getattr(body.source, field)
        if value and source.get(field) != str(value):
            return False
    return (not body.source.asset_id or body.source.page == source.get("page", 1)) and (
        not body.source.recording_id or body.source.segment == source.get("segment", 0))


def graph_edge(item, hint, text):
    edges = item.product["edges"]
    idx = hint.get("edge_index")
    if idx is None:
        # Prefer matching both endpoints over ambiguous single concept mentions.
        targets = [i for i, e in enumerate(edges) if e["start"] in text and e["end"] in text]
        if not targets:
            targets = [i for i, e in enumerate(edges) if e["start"] in text or e["end"] in text]
        if len(edges) > 1 and len(targets) != 1:
            return None
        idx = targets[0] if targets else 0
    if not 0 <= idx < len(edges):
        raise HTTPException(422, "这条关系不存在，请重新打开图谱")
    return idx, edges[idx]


def related_activity(db, owner, conversation, body, hint):
    if hint.get("activity_id"):
        return study.owned(db, owner, hint["activity_id"])
    if "关系" in body.text:
        if body.note_id:
            from .workspace import lookup
            source = lookup(db, owner, body.note_id).source
            if source.get("activity_id") and source.get("edge_index") is not None:
                hint["edge_index"] = source["edge_index"]
                return study.owned(db, owner, source["activity_id"])
        previous = db.scalar(select(messages.c.data).join(runs, messages.c.run_id == runs.c.id)
            .where(runs.c.owner == owner, messages.c.conversation_id == str(conversation),
                messages.c.role == "assistant", messages.c.data["study_skill"].as_string() == "graph")
            .order_by(messages.c.ordinal.desc()).limit(1))
        if previous and previous.get("activity_ids"):
            graph = study.owned(db, owner, previous["activity_ids"][0])
            if graph.kind == "graph" and same_place(body, graph.source):
                return graph
        return None
    if not AGAIN.search(body.text):
        return None
    if prior := previous_quiz(db, owner, conversation):
        for item in reversed(list(study.by_ids(db, owner, prior.data.get("activity_ids", [])).values())):
            if item["kind"] == "quiz" and same_place(body, item["source"]):
                return study.owned(db, owner, item["id"])
    if "变式" in body.text:
        item = last_quiz(db, owner, body.source.model_dump(mode="json") if body.source else None, submitted=True)
        if item and same_place(body, item.source):
            return item
    return None


def from_activity(body, source):
    # A card button references exactly one previously authorized activity.
    return body.model_copy(update={"source": as_source(source), "note_id": source.get("note_id"),
        "attachment_ids": [source["attachment_id"]] if source.get("attachment_id") else [],
        "material_scope": "page", "knowledge_ids": []})


def clarify(message):
    return {"material_clarification": message}


def topic_reply(db, owner, conversation, text):
    """Accept a short topic only on the very next turn of a clarification."""
    text = text.strip()
    problem = re.match(r"^(?:题目|题干|原题)\s*[:：]\s*\S", text)
    if not problem:
        if not re.fullmatch(r"[\w ()（）±+*/=.\-]{2,40}[。]?", text):
            return None
        if re.search(r"^(?:不|没|先|别|算了|取消|停|等|谢谢|好的|嗯|可以|换|继续|我|你|请|帮|查|打开|今天|明天|最近|现在|提醒|还有|什么|怎么|为啥|为什么)|[吗呢嘛]。?$", text):
            return None
    last = db.execute(select(messages.c.data, messages.c.created, messages.c.role)
        .join(conversations, conversations.c.id == messages.c.conversation_id)
        .where(conversations.c.id == str(conversation), conversations.c.owner == owner, ~conversations.c.archived)
        .order_by(messages.c.ordinal.desc()).limit(1)).first()
    if (not last or last.role != "assistant" or last.data.get("study_need") != "worked"
            or last.created < int(time.time() * 1000) - 900_000):
        return None
    return ("分步讲解这道题。" if problem else "用一道例题讲解") + text


def require_current(db, item):
    ref = study.live(db, item)["source"]
    if ref.get("unavailable"):
        raise HTTPException(409, "原资料已移除，请从现有资料继续。")
    if ref.get("changed"):
        raise HTTPException(409, "原笔记已经更新，请打开最新内容再试。")
    return ref


def route(db, owner, conversation, body):
    """Resolve explicit and natural requests once, after replay fingerprinting."""
    text = body.text
    # The same filename may contain numbers or even instructions. Only the
    # authenticated user's actual reference is masked, never the saved turn.
    if re.search(r"\.(?:csv|pptx?|pdf|docx?|md|txt)", text, re.I):
        from .db import Asset
        names = db.scalars(select(Asset.name).where(Asset.owner == owner, Asset.internal_snapshot.is_(False)))
        for name in sorted(set(names), key=len, reverse=True):
            if name in text:
                text = text.replace(name, "表格" if name.lower().endswith(".csv") else "资料")
    config = dict(body.config)
    auto = (body.engine == "qwenpaw" and body.capability == "chat"
            and config.get("auto_route") is True and not config.get("speaking_practice"))
    hint = config.pop("study", None)
    if hint is not None and (not auto or not isinstance(hint, dict)):
        raise HTTPException(422, "学习活动引用无效")
    hint = dict(hint or {})
    def with_page(fields):
        if origin:=fields.pop("library_origin", None):
            return body.model_copy(update={"config":{**config, "auto_route":False}, "source":Source(**origin),
                                           "material_scope":"page"}), fields
        return body.model_copy(update={"config":config}),fields
    if "page_run" in hint or "page_action" in hint or "page_index" in hint:
        from .study_pages import selected
        return with_page(selected(db, owner, conversation, body, hint))
    if hint.get("guide_action") and not (enabled("STUDY_GUIDE") and enabled("STUDY_AUTO")):
        return body, clarify("复习接续暂时关闭了。原来的资料和作答都保留着。")
    for key in ("retry_run", "activity_id", "retry_skill"):
        if key in hint:
            try:
                hint[key] = str(UUID(str(hint[key])))
            except ValueError as exc:
                raise HTTPException(422, "学习活动引用无效") from exc
    if "edge_index" in hint and (type(hint["edge_index"]) is not int or hint["edge_index"] < 0):
        raise HTTPException(422, "请选择图谱中的一条关系")
    edge_tap = (hint.get("activity_id") and "edge_index" in hint and not body.attachment_ids
                and not body.note_id and not body.knowledge_ids and not body.mastery_answer
                and not body.mastery_skip and not body.research_from)
    body = body.model_copy(update={"config": config})
    if (auto and enabled("STUDY_AUTO") and not hint and not body.attachment_ids and not body.knowledge_ids
            and not body.mastery_answer and not body.mastery_skip and not body.research_from):
        if not body.note_id and not (body.source and (body.source.asset_id or body.source.recording_id)):
            from .study_pages import selected, wants_pages
            if wants_pages(text):
                return body, {"study_action": {"kind": "locate"}}
            if fields := selected(db, owner, conversation, body, None):
                return with_page(fields)
        from .study_continuation import pin
        from .study_guide import followup, prepare, resume_text, requested as goal_requested
        if (not body.note_id and not (body.source and (body.source.asset_id or body.source.recording_id))
                and enabled("STUDY_GUIDE")):
            reply = followup(db, owner, conversation, text)
            if reply or resume_text(text) or (explicit_skill(text) == "worked" and goal_requested(text)):
                if fields := prepare(db, owner, conversation, body, reply or hint):
                    return body, fields
        if action := pin(db, owner, conversation, body):
            return body, {"study_action": action}
    if not hint and body.capability == "chat" and not body.attachment_ids and not config.get("speaking_practice"):
        if action := action_for(text):
            if action["kind"] != "recall" or not (explicit_capability(text) or explicit_skill(text)):
                return body, {"study_action": action}
    if (auto and enabled("STUDY_AUTO") and not body.attachment_ids and not body.knowledge_ids
            and not body.mastery_answer and not body.mastery_skip and not body.research_from
            and not body.note_id and not (body.source and (body.source.asset_id or body.source.recording_id))
            and (hint.get("guide_action") or not (hint or explicit_capability(text) or explicit_skill(text)))):
        from .study_guide import prepare
        if fields := prepare(db, owner, conversation, body, hint, selected=bool(hint.get("guide_action"))):
            return body, fields
    retry = bool(RETRY.fullmatch(text) or hint.get("retry_run"))
    skill, extra = None, {}
    if auto and (enabled("STUDY_AUTO") or hint or retry):
        if hint.get("explain"):
            if not hint.get("activity_id"):
                raise HTTPException(422, "请选择要解释的关系")
            item = study.owned(db, owner, hint["activity_id"])
            if item.kind != "graph":
                raise HTTPException(422, "请选择图谱中的一条关系")
            source = require_current(db, item)
            pair = graph_edge(item, hint, text)
            if not pair:
                return body, clarify("点中想问的关系，再按“讲解这条”即可。")
            return from_activity(body, source), {"study_focus": pair[1]}
        requested = "deep_question" if retry else explicit_capability(text)
        if hint.get("retry_skill"):
            previous = db.execute(select(runs, messages.c.data).join(messages, messages.c.run_id == runs.c.id)
                .where(runs.c.owner == owner, runs.c.conversation_id == str(conversation),
                       runs.c.id == hint["retry_skill"], messages.c.role == "assistant")).mappings().first()
            if not previous or not previous.data.get("study_retry"):
                return body, clarify("这项学习活动已经处理过，结果保留在原对话中。")
            skill = previous.payload["study_skill"]
            body = inherit_material(body, previous.payload)
            extra.update(retry_parent=previous.id, skill_request=previous.payload.get("skill_request", previous.text))
            for k in ("guide_topic", "guide_link"):
                if previous.payload.get(k):
                    extra[k] = previous.payload[k]
            if previous.payload.get("practice"):
                requested = "deep_question"
                config.update(previous.payload.get("config", {}))
        elif not (hint or retry):
            skill = explicit_skill(text)
            # The interactive quiz protocol has a fixed capacity. An ordinary
            # chat request can still be answered in full by the current model.
            if (requested == "deep_question" and question_count(instruction(text)) > practice.MAX_CARDS
                    and not re.search(r"点选|题卡|交互式", text)):
                return body, {}
            if (not skill and not requested and not (body.source or body.attachment_ids or body.note_id or body.knowledge_ids)
                    and (reply := topic_reply(db, owner, conversation, text))):
                skill = "worked"
                extra["skill_request"] = reply
            if skill == "worked" and requested == "deep_question" and not re.search(
                    r"单选|选择题|考考?我|练习题|自测|再.{0,3}出题|变式题", text):
                requested = None
        if skill and not enabled("STUDY_SKILLS"):
            return body, clarify("新建学习活动暂时关闭了。之前的学习记录仍可以打开。")
        brief_example = skill == "worked" and re.fullmatch(WORKED_SHORT, re.sub(r"[，。！!,\s]", "", text))
        given_problem = skill == "worked" and re.search(r"(?:题目|题干|原题)\s*[:：]\s*\S", text)
        if (skill and not (body.source or body.attachment_ids or body.note_id or body.knowledge_ids)
                and not given_problem and not extra.get("skill_request") and (REFER.search(text) or brief_example)):
            from .study_guide import handoff
            transfer = handoff(db, owner, conversation) if skill != "lab" else None
            if transfer:
                source, link = transfer
                body = from_activity(body, source)
                if link and link.get("topic"):
                    extra["guide_topic"] = link["topic"]
                if link and requested != "deep_question":
                    extra["guide_link"] = link
            elif earlier := earlier_turn(db, owner, conversation):
                body = inherit_material(body, earlier.payload)
                if brief_example and earlier.payload.get("study_skill") and not (
                        body.source or body.attachment_ids or body.note_id or body.knowledge_ids):
                    extra["guide_topic"] = (earlier.payload.get("guide_topic")
                        or earlier.payload.get("skill_request") or earlier.text)[:480]
        if (brief_example and not (body.source or body.attachment_ids or body.note_id or body.knowledge_ids
                                   or extra.get("guide_topic") or extra.get("skill_request"))):
            return body, {**clarify("想看哪个知识点的例题？回个名称就行，比如“信道容量”。有原题也可以贴在“题目：”后面。"),
                          "study_need": "worked"}
        if skill:
            extra["study_skill"] = skill
            if requested != "deep_question":
                if not hint and not retry and not extra.get("skill_request") and not extra.get("guide_link"):
                    from .study_pages import explicit_page_skill
                    if pinned := explicit_page_skill(db, owner, body, skill):
                        return body, pinned
                return body, extra
        if requested:
            body = body.model_copy(update={"engine": "deeptutor", "capability": requested})
    if body.engine != "deeptutor" or body.capability != "deep_question":
        return body, {}
    if (config.get("mode") == "mimic" or config.get("question_types") not in (None, [], ["choice"])
            or OTHER_TYPE.search(instruction(text)) or config.get("followup_question_context")):
        return body, {}
    if not enabled("STUDY_QUIZ"):
        return body, clarify("出题暂时关闭了。已经出的题仍可以作答和查看。")
    spec = {"count": question_count(instruction(text), config.get("num_questions"))}
    if retry:
        prior = previous_quiz(db, owner, conversation, hint.get("retry_run"))
        missing = (prior.data.get("study_issue") or {}).get("missing") if prior else None
        if not missing:
            return body, clarify("这段对话里没有待补的题。")
        old = prior.payload
        spec = {**old["practice"], "count": missing,
                "request": old["practice"].get("request", prior.text)}
        extra["retry_parent"] = prior.id
        answered = study.by_ids(db, owner, prior.data.get("activity_ids", []))
        spec["exclude"] = (spec.get("exclude", []) + [
            q["product"]["question"] for q in answered.values() if q["kind"] == "quiz"])[-8:]
        body = inherit_material(body, old)
    elif not skill and (item := related_activity(db, owner, conversation, body, hint)):
        source = require_current(db, item)
        body = from_activity(body, source)
        if item.kind == "graph":
            if "edge_index" not in hint and re.search(r"没把握|上次答错|上次选错|错过|最弱|薄弱", text):
                status = study.live(db, item).get("edge_progress", {})
                if status.get("suggested") is None:
                    return body, clarify("这张图暂时没有能确定的薄弱项。点一条关系就能直接练。")
                hint["edge_index"] = status["suggested"]
            pair = graph_edge(item, hint, text)
            if pair is None:
                return body, clarify("想练图里的哪条关系？点中它再按“考我这条”就行。")
            idx, focus = pair
            spec.update(focus=focus, activity_id=item.id, edge_index=idx)
            if spec["count"] == 1:
                from .study_guide import handoff
                if (transfer := handoff(db, owner, conversation, activity_id=item.id)) and transfer[1]:
                    extra["guide_link"] = transfer[1]
                    if step := transfer[1].get("step"):
                        step["focus"] = " → ".join(focus[k] for k in ("start", "relation", "end"))
                        if edge_tap and enabled("STUDY_SKILLS"):
                            # One tap already selects an exact relationship, a checked
                            # passage and one question. Reuse the guided blind checker.
                            link = {k: v for k, v in transfer[1].items() if k != "step"}
                            link.update(mode="test", brief=True, source_only=True,
                                        edge=dict(activity_id=item.id, edge_index=idx))
                            return body.model_copy(update={"engine": "qwenpaw", "capability": "chat"}), {
                                "guide_request": link, "guide_step": dict(skill="quiz", **step)}
                    if transfer[1].get("topic"):
                        extra["guide_topic"] = transfer[1]["topic"]
        elif item.kind == "quiz":
            spec["variant_of"] = item.variant_of or item.id
            spec.update(exclude=[item.product["question"]], focus="同一个知识点，换情境或条件，结合上题重新命题。")
            if source.get("activity_id") and source.get("edge_index") is not None:
                parent = study.owned(db, owner, source["activity_id"])
                require_current(db, parent)
                if parent.kind == "graph":
                    idx, focus = graph_edge(parent, source, text)
                    spec.update(focus=focus, activity_id=parent.id, edge_index=idx)
        else:
            from .study_skills import TRANSFER, public_text
            if item.kind == "worked":
                text_for_quiz = TRANSFER + "原例题题干如下。\n" + item.product["problem"]
            else:
                text_for_quiz = public_text(item.kind, item.product)[:4800]
            spec.update(focus=text_for_quiz)
    if not 1 <= spec["count"] <= practice.MAX_CARDS:
        return body, clarify(f"一次可以出 1 到 {practice.MAX_CARDS} 道单选。想先练几道？")
    if not (body.source or body.attachment_ids or body.note_id or body.knowledge_ids or spec.get("focus") or retry):
        earlier = earlier_turn(db, owner, conversation)
        unspecific = re.fullmatch(
            r"(?:请|帮我|给我|就|这[里段页章]|考考?我|一下|测测我|再|来|出|练|个|要|题|道|单选|选择|练习|"
            r"点选|能|可|一|两|二|三|四|五|六|七|八|九|十|\d|几|吧|[,，。！!？?\s])+",
            instruction(text))
        if earlier and (REFER.search(text) or unspecific):
            body = inherit_material(body, earlier.payload)
        elif not earlier and unspecific:
            return body, clarify("想练哪一段？打开课件那一页，或直接发一个知识点就行。")
    config.update(num_questions=spec["count"], question_types=["choice"], per_type_counts={"choice": spec["count"]})
    return body, {"practice": spec, **extra}


def describe(row, explain):
    p, a = row.product, row.answer
    letter = practice.CHOICES[a["choice"]]
    selected = a.get("selected", p["options"][a["choice"]])
    def option(prefix, text):
        return prefix + text + ("" if text.rstrip().endswith(("。", ".", "?", "？", "!", "！")) else "。")
    lines = [option(f"你选了 {letter}，", selected)]
    from .study_progress import LABELS
    if flag := LABELS.get((row.reflection or {}).get("kind")):
        lines.append(f"你对这次作答的说明是“{flag}”。")
    if a.get("reason"):
        lines += ["你当时写的是", "\n".join("> " + s for s in a["reason"].splitlines())]
    elif not explain:
        lines.append("当时没有写理由。")
    if explain:
        if a["correct"]:
            lines.append("这题你答对了。")
        else:
            correct = p["correct"]
            lines.append(option(f"这题应选 {practice.CHOICES[correct]}，", p["options"][correct]))
        lines.append(p["explanation"])
    return "\n\n".join(lines), {"study_source": practice.location(row.source), "study_receipt": row.id}


def local_result(db, run):
    """Called under the run lock, after assessment review. A text submission and
    its durable assistant reply commit together, even when the client retries."""
    action = run.payload["study_action"]
    kind = action["kind"]
    if kind == "guide":
        from .study_guide import local_result as guide_result
        return guide_result(db, run, action)
    if kind == "locate":
        from .study_pages import locate
        answer, details = locate(db, run)
        if waiting := details.get("page_wait"):
            from .study_wait import register
            register(db, run, waiting)
        return answer, details
    if kind == "continuation":
        from .study_continuation import result
        return result(db, run, action)
    if kind == "paper_zero":
        from .planning_tools import requested_exam_result
        result = requested_exam_result(db, run)
        if not result:
            return "还没找到这张卷子的批改记录。", {}
        items = [f"第 {i} 题\n\n" + (line["student_answer"] or "未作答")
                 for i, line in enumerate(result["marked_answers"], 1) if line["points"] == 0]
        return ("\n\n".join(items) or "这张卷子没有零分题。"), {}
    if kind == "submit":
        found = db.execute(select(activities).where(activities.c.owner == run.owner,
            activities.c.kind == "quiz", activities.c.id.startswith(action["code"]))
            .limit(2).with_for_update()).mappings().all()
        if len(found) != 1:
            return "题号没有对应到唯一的练习。请打开原题再选一次。", {}
        row = found[0]
        try:
            study.submit(db, row, study.Answer(choice=action["choice"], reason=action["reason"], submission_id=UUID(run.id)))
        except HTTPException as exc:
            return exc.detail, {}
        return describe(study.owned(db, run.owner, row.id), True)
    scope = dict(run.payload.get("source") or {})
    if run.payload.get("note_id"):
        scope["note_id"] = run.payload["note_id"]
    row = last_quiz(db, run.owner, scope, run.payload.get("course_hint"), submitted=True)
    if not row:
        return "这里还没有已提交的选择题。草稿和跳过的题没有计入作答。", {}
    return describe(row, action["explain"])
