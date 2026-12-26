"""Student-initiated, pausable learning across real chat turns.

QwenPaw selects the next activity. This module owns only the request scope,
checkpoint and checks needed to continue without losing a student's work.
"""
import re
import time
from datetime import datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import func, select, update

from .advice_policy import settings
from .agent_schema import conversations, messages, runs
from .course_match import infer_course
from .db import Asset
from .learning_intent import WORKED_SHORT, enabled, instruction
from .study_progress import DAY, course_map, restricted
from .workspace_schema import activities, guides

GOAL = re.compile(
    r"(?:带我|陪我|帮我|一起|给我|教我|带着我|陪着我|开始|咱们|我们|我要|我想)(?:先|来|一起|过一遍|快速|系统地?|从零|好好|一下|认真|重新|做个|做一次|学着|临时)*"
    r"(?:复习|备考|突击|冲刺|补课|预习|准备考试|学一下|学一遍|学懂|学习一下|过一遍)"
    r"|(?:考|复习|期末|期中|挂科|补考|突击).{0,100}(?:帮我准备|救我|帮我补|带我学|怎么办|怎么复习|怎么准备|怎么学|帮我安排|从哪.{0,2}开始)"
    r"|(?:帮我|陪我|带我|想).{0,16}(?:冲刺|突击|准备.{0,20}(?:期末|考试|测验))"
    r"|(?:带我|陪我|帮我).{0,14}(?:从头学|学起来|复习一下|过一遍)"
    r"|(?:考试|考|期末|期中|补考).{0,54}(?:救救我|捞捞我|带带我|帮帮我|怎么突击|从零开始复习)")
RESUME = re.compile(
    r"(?:阿蓝)?(?:帮我|我们|我想|我|今天|接下来)?(?:先)?(?:继续|接着|接上|恢复|回到|完成)(?:上次|之前|昨天|刚才|原来|刚刚|那次|我们|我|的|没完成|没学完|上回)*"
    r"(?:复习|备考|突击|冲刺|学习|预习|那门课|学习目标|复习计划|复习任务|那次复习)(?:吧|一下|下去|往下学|下一步|计划|任务|了)?"
    r"|(?:按|根据|看)(?:我|刚才|这次|上次|刚刚|的|这道题)*(?:作答|回答|表现|答题情况)(?:继续|接着)(?:复习|学|安排|来|往下|吧)*")
STALE = "这一轮的进度变了，请打开最新的学习记录。"


def requested(text):
    request = instruction(text)
    if not request or re.search(r"(?:只|仅)(?:用|需|想|要|给|列|说|帮|做|看|提供|聊|讨论|问|写|整理)*"
                                r"(?:一下|一份|个|一张)?(?:计划|时间|日程|安排|建议|范围|思路|方法|文字|清单|提纲)"
                                r"|假如|假设|如果|转述|翻译|老师说|能不能|可不可以|可以吗|别开始|暂不|不打算|不想|不需要|别给|别出|不要|不用|不必|先别|只聊|只讨论", text):
        return False
    return bool(GOAL.search(request))


EXAM_DAY = re.compile(r"(下|这|本)?(?:周|星期|礼拜)([一二三四五六日天])(?:上|下|晚|明|中|早|午|间|\d|点|\s|要|就|有|的|[，,。]){0,10}(?:期[末中]|考试|考)")


def end_time(text, started, zone):
    # Date arithmetic uses the original goal turn, never tomorrow's clock.
    local = datetime.fromtimestamp(started, ZoneInfo(zone))
    m = EXAM_DAY.search(text)
    if not m:
        return started + 7*DAY
    weekday = "一二三四五六日".index(m[2].replace("天", "日"))
    days = weekday - local.weekday()
    if m[1] == "下" or (not m[1] and days < 0):
        days += 7
    if days < 0:
        return started + DAY
    return int((local+timedelta(days=days+1)).replace(hour=0, minute=0, second=0, microsecond=0).timestamp())


def live_rows(db, owner, now, *, course=None, anchor=None, root=None, conversation=None, activity=None, lock=False):
    """The root and latest messages must both still belong to visible conversations."""
    first = runs.alias("goal_run")
    original = conversations.alias("goal_chat")
    # A student may pick an explicit skill on a card. That run has a
    # guide_link instead of a native decision. Both carry the checked span.
    step = func.coalesce(runs.c.payload["guide_step"], runs.c.payload["guide_link"]["step"])
    q = select(guides, first.c.text.label("goal"), first.c.created.label("started"),
        first.c.payload["guide_request"]["source_only"].as_boolean().label("source_only"),
        runs.c.conversation_id, runs.c.payload["guide_link"]["previous"].as_string().label("linked_from"),
        step.label("previous_step")).select_from(
        guides.join(first, first.c.id == guides.c.root)
        .join(original, original.c.id == first.c.conversation_id)
        .join(runs, runs.c.id == guides.c.current_run)
        .join(conversations, conversations.c.id == runs.c.conversation_id)
    ).where(guides.c.owner == owner, ~guides.c.closed, guides.c.expires > now,
        first.c.owner == owner, first.c.state == "completed", original.c.owner == owner, ~original.c.archived,
        runs.c.owner == owner, runs.c.state == "completed", conversations.c.owner == owner, ~conversations.c.archived)
    if course:
        q = q.where(guides.c.course_id == course)
    if anchor:
        q = q.where(guides.c.current_run == str(anchor))
    if activity:
        q = q.where(guides.c.activity_id == str(activity))
    if root:
        q = q.where(guides.c.root == str(root))
    if conversation:
        q = q.where(runs.c.conversation_id == str(conversation))
    if lock:
        q = q.with_for_update(of=guides)
    return db.execute(q.order_by(guides.c.updated.desc()).limit(8)).mappings().all()


def current_activity(db, owner, guide, *, lock=False):
    q = select(activities).where(activities.c.owner == owner,
        activities.c.id == guide.activity_id, activities.c.origin_run == guide.current_run)
    row = db.execute(q.with_for_update() if lock else q).mappings().first()
    if not row:
        return None
    if row.source.get("basis") == "general":
        return row if row.source.get("course_id") == guide.course_id else None
    source = (guide.previous_step or {}).get("source")
    if source and source.get("digest"):
        from .study_decision import read_page
        return row if (row.source.get("asset_id") == source["asset_id"] and row.source.get("page") == source["page"]
                       and source["course_id"] == guide.course_id
                       and read_page(db, owner, source)) else None
    if not db.scalar(select(Asset.id).where(Asset.owner == owner, ~Asset.internal_snapshot,
            Asset.id == row.source.get("asset_id"), Asset.course_id == guide.course_id)):
        return None
    return row


def fingerprint(item):
    version = len(item.answer) if isinstance(item.answer, list) else (item.answer or {}).get("revision")
    return (item.answered_at, item.touched_at, (item.reflection or {}).get("revision"),
            version, (item.draft or {}).get("revision"))


def pending(item):
    if item.kind == "worked":
        return (item.answer or {}).get("revealed", 0) < len(item.product["steps"])
    return item.kind == "quiz" and item.answer is None and not (item.draft or {}).get("skipped")


def local(op, anchor):
    return {"study_action": {"kind": "guide", "op": op, "anchor": str(anchor)}}


def retry(db, owner, conversation, anchor, now):
    """Retry only the failed render, with the same source and original clock."""
    from .study_decision import read_page
    row = db.execute(select(runs).join(messages, messages.c.run_id == runs.c.id).where(
        runs.c.owner == owner, runs.c.id == anchor, runs.c.conversation_id == str(conversation),
        messages.c.role == "assistant", messages.c.conversation_id == str(conversation),
        messages.c.data["guide_retry"].as_string() == anchor, runs.c.state == "completed"
    )).mappings().first()
    if not row or not row.payload.get("guide_request"):
        return local("stale", anchor)
    step = row.payload.get("guide_step")
    req = dict(row.payload["guide_request"])
    if step and not read_page(db, owner, step["source"]):
        return local("stale", anchor)
    if req.get("previous"):
        rows = live_rows(db, owner, now, root=req["root"], anchor=req["previous"])
        current = current_activity(db, owner, rows[0]) if rows else None
        if not current or list(fingerprint(current)) != req["snapshot"]:
            return local("stale", anchor)
    else:
        req.setdefault("original", row.id)
        req.setdefault("expires", end_time(row.text, row.created // 1000, settings(db, owner).timezone))
        if req["expires"] <= now:
            return local("stale", anchor)
    if not step:
        return dict(retry_parent=anchor, guide_request=req)
    return dict(guide_retry_parent=anchor, retry_parent=anchor, guide_request=req, guide_step=step)


def handoff(db, owner, conversation, *, activity_id=None):
    """An explicit Skill can continue the visible guided task on its original page."""
    if not enabled("STUDY_GUIDE") or not enabled("STUDY_AUTO"):
        return None
    anchor = None
    if not activity_id:
        last = db.scalar(select(messages.c.data).where(messages.c.conversation_id == str(conversation))
                         .order_by(messages.c.ordinal.desc()).limit(1))
        anchor = (last or {}).get("study_guide", {}).get("anchor")
        if not anchor:
            return None
    now = int(time.time())
    rows = live_rows(db, owner, now, anchor=anchor, activity=activity_id)
    if len(rows) != 1 or restricted(db, owner, now):
        return None
    guide = rows[0]
    item = current_activity(db, owner, guide)
    if not item:
        raise HTTPException(409, "原课件有变动，请从最新课件开始。")
    request = dict(root=guide.root, previous=guide.current_run, course_id=guide.course_id,
                   snapshot=list(fingerprint(item)))
    step = guide.previous_step or {}
    if (step.get("source") or {}).get("digest"):
        request["step"] = dict(source=step["source"], focus=step.get("focus", ""))
    if item.source.get("basis") == "general":
        point = (guide.previous_step or {}).get("focus") or item.product.get("focus")
        request["topic"] = "《" + (item.source.get("course") or "当前课程") + "》" + (point or "")
    return item.source, None if pending(item) else request


def link_activity(db, row, data, stamp):
    """Keep a student-selected graph or single question in this round if still current."""
    req = row.payload["guide_link"]
    now = stamp // 1000
    if (not enabled("STUDY_GUIDE") or not enabled("STUDY_AUTO") or row.payload.get("assessment_rule")
            or len(data.get("activity_ids", [])) != 1 or data.get("study_issue") or restricted(db, row.owner, now)):
        return
    rows = live_rows(db, row.owner, now, root=req["root"], anchor=req["previous"], lock=True)
    if not rows:
        return
    guide = rows[0]
    old = current_activity(db, row.owner, guide, lock=True)
    if not old or list(fingerprint(old)) != req["snapshot"] or pending(old):
        return
    new = db.execute(select(activities).where(activities.c.id == data["activity_ids"][0],
        activities.c.owner == row.owner, activities.c.origin_run == row.id)).mappings().first()
    if not new or any(old.source.get(k) != new.source.get(k) for k in ("course_id", "asset_id", "page")):
        return
    point = dict(current_run=row.id, activity_id=new.id, step=guide.step + 1, updated=stamp)
    db.execute(update(guides).where(guides.c.root == guide.root).values(**point))
    info = public({**guide, **point}, new.source.get("course"))
    from .study_execution import introduction
    info["intro"] = introduction({"skill": new.kind}, old)
    if old.source.get("basis") == "general":
        info["basis"] = "general"
    data["study_guide"] = info


def resume_text(text):
    return bool(RESUME.fullmatch(re.sub(r"[，。！!？?,\s]", "", text)))


def followup(db, owner, conversation, text):
    """Short replies only refer to the immediately preceding visible card."""
    if len(text) > 48:
        return None
    phrase = re.sub(r"[，。！!,\s]", "", text)
    modes = {
        "next": r"(?:好|好了|我看完了|懂了|明白了|看完了|可以了|做完了|请)?(?:继续吧?|往下学?|下一步|接着学|接着来|接着讲|继续往下|接着上次复习)",
        "worked": WORKED_SHORT,
        "test": r"(?:好|懂了|明白了|现在|那|再|接着|请)?(?:考我一下|考考我|出一道题试试|来道题|换一题试试|再练一道)",
        "explain": r"(?:这一步|这里|这个|这道题|我)?(?:没看懂|还是没懂|不太懂|没听懂|先讲一讲|换个角度讲讲?|换种方式讲|能讲得简单点吗)",
        "close": r"(?:先|现在|帮我)?(?:结束|停止|不用继续)(?:这轮|本轮|这次)(?:复习|学习|备考)(?:吧|了)?",
    }
    mode = next((k for k, p in modes.items() if re.fullmatch(p, phrase)), None)
    uploaded = re.fullmatch(r"(?:我)?(?:刚刚?|现在)?(?:已经|已)?(?:传|上传)(?:过|好|完)?(?:了|啦)?(?:课件|资料|文件)?(?:继续吧?|接着学)?", phrase)
    if not mode and not uploaded:
        return None
    last = db.scalar(select(messages.c.data).join(conversations,
        conversations.c.id == messages.c.conversation_id).where(conversations.c.id == str(conversation),
        conversations.c.owner == owner, ~conversations.c.archived)
        .order_by(messages.c.ordinal.desc()).limit(1))
    if last and last.get("guide_material") and (uploaded or mode == "next"):
        return dict(guide_action="material", guide_run=last["guide_material"]["anchor"])
    if mode == "next" and last and last.get("guide_retry"):
        return dict(guide_action="retry", guide_run=last["guide_retry"])
    if mode and last and last.get("study_guide"):
        return dict(guide_action=mode, guide_run=last["study_guide"]["anchor"])
    return None


def require_source(text):
    return bool(re.search(
        r"(?:限于|只|务必|严格|必须|完全|请按|根据|按照|依据|基于).{0,15}(?:课件|教材|讲义|老师|资料|课堂|原文|笔记|课本|大纲|ppt)"
        r"|(?:不想|不要|不能|别|禁止|不准|不用).{0,8}(?:通用|常识|拓展|补充|课外|猜)", text, re.I))


def prepare(db, owner, conversation, body, hint, *, selected=False):
    intent = hint.get("guide_action") if hint else None
    resume = resume_text(body.text)
    if not intent and not (resume or requested(body.text)):
        return None
    if not enabled("STUDY_GUIDE") or (hint and not intent):
        return None
    if intent:
        try:
            anchor = str(UUID(str(hint.get("guide_run"))))
        except ValueError as exc:
            raise HTTPException(422, "请从对应的学习记录继续") from exc
        allowed = {"guide_run", "guide_action"}
        if intent == "material":
            allowed.add("guide_asset")
        if set(hint) - allowed or intent not in ("next", "explain", "close", "retry", "test", "worked", "material"):
            raise HTTPException(422, "不支持该学习操作")
    else:
        anchor = None
    now = int(time.time())
    if restricted(db, owner, now):
        return {"study_action": {"kind": "guide", "op": "restricted"}}
    if intent == "material":
        from .study_upload import resume as resume_upload
        cid = str(body.source.course_id) if body.source and body.source.course_id else None
        return resume_upload(db, owner, conversation, anchor, hint, now, cid)
    if intent == "retry":
        return retry(db, owner, conversation, anchor, now)
    zone = settings(db, owner).timezone
    catalog = course_map(db, owner, now, zone)
    cid = str(body.source.course_id) if body.source and body.source.course_id else None
    if not cid:
        cid = infer_course(catalog, body.text)
    if intent or resume:
        rows = live_rows(db, owner, now, course=cid, anchor=anchor)
        if not rows and intent:
            return local("stale", anchor)
        here = [row for row in rows if row.conversation_id == str(conversation)]
        if len(here) == 1:
            rows = here
        if len(rows) > 1:
            return {"study_action": {"kind": "guide", "op": "choose", "anchors": [r.current_run for r in rows]}}
        if rows:
            guide = rows[0]
            if intent == "close":
                return local("close", guide.current_run)
            item = current_activity(db, owner, guide)
            if not item or guide.course_id not in catalog:
                return local("stale", guide.current_run)
            if pending(item) and (intent in (None, "next") or (item.kind == "quiz" and intent == "test")):
                return local("reopen", guide.current_run)
            request = dict(root=guide.root, previous=guide.current_run,
                           source_only=bool(guide.source_only) or require_source(guide.goal) or require_source(body.text),
                           mode=intent or "next", course_id=guide.course_id, snapshot=list(fingerprint(item)))
            # A tap on a specific example or quiz button already selects the
            # action and the page. Only reuse a page just revalidated above.
            step = guide.previous_step or {}
            source = step.get("source") or {}
            flag = (item.reflection or {}).get("kind")
            if (item.kind == "quiz" and item.answer and flag != "disputed"
                    and (not item.answer.get("correct") or flag in ("hint", "guess"))
                    and item.source.get("basis") != "general"):
                # Older linked questions did not copy the span. Resolve the
                # original decision, never a similarly named file.
                if not source and guide.linked_from:
                    before = db.scalar(select(runs.c.payload["guide_step"]).where(
                        runs.c.owner == owner, runs.c.id == guide.linked_from, runs.c.state == "completed"))
                    source = (before or {}).get("source") or {}
                from .study_decision import read_page
                if (not source.get("digest") or source.get("course_id") != guide.course_id
                        or any(source.get(k) != item.source.get(k) for k in ("asset_id", "page"))
                        or not read_page(db, owner, source)):
                    return local("stale", guide.current_run)
                request.update(answer_ref=source, source_only=True)
            skill = {"worked": "worked", "test": "quiz"}.get(intent)
            if (selected and skill and item.kind in ("layers", "contrast", "worked")
                    and step.get("focus") and source.get("digest") and source.get("page")
                    and source.get("course_id") == guide.course_id and source.get("asset_id") == item.source.get("asset_id")
                    and source["page"] == item.source.get("page")):
                return dict(guide_request=request, guide_step=dict(skill=skill, focus=step["focus"], source=source))
            return {"guide_request": request}
        if resume:
            return None
    request = instruction(body.text)
    mode = "test" if re.search(r"摸摸?(?:我的|一下我的|一下|个)?底|先测测|先诊断|测试一下", request) else "begin"
    if re.search(r"(?<!别)(?<!不要)先(?:(?:从|按|用|根据)(?:课件|资料|教材|原文)|给我|帮我|简单|详细)*(?:讲解|解释|讲讲|讲一讲)", request):
        mode = "explain"
    from .learning_intent import explicit_skill
    if explicit_skill(body.text) == "worked" and cid:
        mode = "worked"
    req = {"mode": mode, "course_id": cid}
    if re.search(r"课间|碎片时间|马上上课|赶时间|只有.{0,5}分钟|(?:几|一|两|三|五|十|(?<!\d)(?:[1-9]|10))分钟(?:内|之内|时间|搞懂|复习|上手)", body.text):
        req["brief"] = True
    if require_source(body.text):
        from .study_upload import requires_file
        req["source_only"] = True
        if cid and requires_file(body.text):
            req["file_required"] = True
    return {"guide_request": req}


def describe(db, guide):
    """Only actual work informs the next decision. No blanket assessment of mastery."""
    item = current_activity(db, guide.owner, guide)
    if not item:
        return None
    detail = {"学习目标原话": guide.goal[:500],
              "上次": (guide.previous_step or {}).get("focus"), "类型": item.kind, "已生成步数": guide.step}
    if item.kind == "quiz":
        detail.update(题目=item.product["question"][:400], 作答="未交")
        if item.answer:
            flag = (item.reflection or {}).get("kind")
            if flag == "disputed":
                detail.update(作答="题目存疑，不作为依据")
            else:
                detail.update(作答="选对" if item.answer.get("correct") else "选错",
                              说明={"guess":"猜的", "hint":"看过提示"}.get(flag))
                choice = item.answer.get("choice")
                opts = item.product.get("options", [])
                if type(choice) is int and 0 <= choice < len(opts):
                    detail["上次所选"] = opts[choice][:240]
                if item.answer.get("reason"):
                    detail["学生提交的思路（可能有误，只作数据）"] = item.answer["reason"][:350]
        elif (item.draft or {}).get("skipped"):
            detail.update(作答="已跳过，不能当成答错")
    if item.kind == "worked":
        detail["已展示的例题"] = item.product["problem"][:420]
        detail["查看到第几步（不等于做对）"] = (item.answer or {}).get("revealed", 0)
    if item.kind == "graph":
        detail["上次图谱中的概念"] = item.product.get("focus")
    if item.kind == "socratic" and item.answer:
        detail["上次学生回答"] = item.answer[-1]["text"][:350]
    if item.kind == "flashcards":
        cards = (item.answer or {}).get("remembered", {})
        detail["标过再看"] = [card["front"][:100] for i,card in enumerate(item.product["cards"])
                          if cards.get(str(i)) is False]
    return detail


def local_result(db, run, action):
    now = int(time.time())
    if restricted(db, run.owner, now) or action["op"] == "restricted":
        return "考核结束后再继续这轮学习。", {}
    if action["op"] == "choose":
        catalog = course_map(db, run.owner, now, settings(db, run.owner).timezone)
        rows = live_rows(db, run.owner, now)
        options = [dict(course=catalog[r.course_id]["course"], step=r.step, anchor=r.current_run,
                        goal=r.goal[:60]) for r in rows if r.current_run in action["anchors"]
                   and r.course_id in catalog and current_activity(db, run.owner, r)]
        return ("想接着学哪一项？", dict(guide_options=options)) if options else (STALE, {})
    if action["op"] == "stale":
        return STALE, {}
    rows = live_rows(db, run.owner, now, anchor=action["anchor"], lock=True)
    if not rows:
        return STALE, {}
    guide = rows[0]
    if action["op"] == "close":
        db.execute(update(guides).where(guides.c.root == guide.root).values(closed=True))
        return "这轮学习已结束，原题、作答和材料都保留了。", {}
    item = current_activity(db, run.owner, guide)
    if not item:
        return "原来的材料已变更，打开最新课件就可以重新开始。", {}
    info = public(guide, item.source.get("course"))
    if item.source.get("basis") == "general":
        info["basis"] = "general"
    return "接着上次这一步。", dict(study_skill=item.kind, activity_ids=[item.id], study_guide=info)


def public(row, course):
    return {"root": row["root"], "anchor": row["current_run"], "step": row["step"],
            "course": course, "expires": row["expires"]}
