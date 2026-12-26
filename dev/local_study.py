"""Run the desktop's reading and study turns without giving the model host tools."""
import asyncio
import json
import logging
import time
from typing import Literal

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, Field, create_model
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from learning import agent_store as store, local_model, study_calls
from learning.agent_knowledge import selected_collections
from learning.agent_schema import messages
from learning.agent_worker import execute
from learning.attachment_material import bounded
from learning.chat_attachments import attachment_prompt
from learning.db import Asset, Binding, sessions
from learning.library_index import ready
from learning.library_schema import documents, pages
from learning.study import run_model
from learning.study_decision import Decision, choose_step
from learning.study_execution import guidance
from learning.study_pages import fast_step, question_sources, reference
from learning.study_skills import finalize_skill, quote_from, schemas, source_text


class Reply(BaseModel):
    answer: str = Field(min_length=1, max_length=2400)
    quotes: list[str] = Field(max_length=2)


def citations(db, run, material, quotes):
    """Anchor each excerpt in both the retrieved context and the live owned page."""
    p, owner = run["payload"], run["owner"]
    source = p.get("source_info") or {}
    ids = set(p.get("auto_file_ids", []))
    for row in selected_collections(db, owner, p.get("knowledge_ids", [])):
        ids.update(a["id"] for a in row.assets)
    if source.get("asset_id"):
        ids = {source["asset_id"]}
    refs = []
    for raw in quotes:
        if not ids or not 6 <= len(raw.strip()) <= 320:
            continue
        original = quote_from(material, raw.strip())
        if not original:
            continue
        quote = " ".join(original.split())
        pos = func.strpos(pages.c.body, quote)
        query = (select(Asset.id, Asset.course_id, pages.c.page, pages.c.body, pos.label("start"))
                 .join(documents, documents.c.asset_id == Asset.id).join(pages, pages.c.asset_id == Asset.id)
                 .where(Asset.id.in_(ids), Asset.owner == owner, ~Asset.internal_snapshot,
                        Asset.course_id.is_not(None), ready(), pos > 0))
        if source.get("asset_id") and source.get("page") and not source.get("whole_document"):
            query = query.where(pages.c.page == source["page"])
        row = db.execute(query.order_by(Asset.id, pages.c.page).limit(1)).first()
        if not row or any((r["asset_id"], r["page"]) == (row.id, row.page)
                          and r["start"] <= row.start and row.start + len(quote) <= r["start"] + r["size"]
                          for r in refs):
            continue
        # In glossaries, captions and conditions can precede the matched definition.
        start = max(0, row.start - 1 - 160)
        stop = min(len(row.body), row.start - 1 + len(quote) + 160)
        if start:
            start = max(start, row.body.find("。", start, row.start - 1) + 1)
        if stop < len(row.body):
            end = row.body.rfind("。", row.start - 1 + len(quote), stop)
            if end >= 0:
                stop = end + 1
        refs.append(dict(reference(row.course_id, row.id, dict(page=row.page, start=start + 1,
                         excerpt=row.body[start:stop])), role="topic"))
    if not refs and source.get("asset_id") and source.get("page") and not source.get("whole_document"):
        # Keep the selected page navigable when a formula was typeset differently.
        row = db.execute(select(Asset.course_id, pages.c.body)
                         .join(documents, documents.c.asset_id == Asset.id)
                         .join(pages, pages.c.asset_id == Asset.id)
                         .where(Asset.owner == owner, Asset.id == source["asset_id"], ready(),
                                ~Asset.internal_snapshot, pages.c.page == source["page"])).first()
        if row and row.course_id and quote_from(material, row.body[:320]):
            refs.append(dict(reference(row.course_id, source["asset_id"],
                                       dict(page=source["page"], start=1, excerpt=row.body[:320])), role="topic"))
    return refs


def context(run):
    p = run["payload"]
    with sessions() as db:
        refs = question_sources(db, run)
        previous = db.execute(select(messages.c.role, messages.c.text).where(
            messages.c.conversation_id == run["conversation_id"],
            messages.c.run_id.is_distinct_from(run["id"]), messages.c.role.in_(("user", "assistant"))
        ).order_by(messages.c.ordinal.desc()).limit(4)).all()
        from learning.study_journal import context as corrections
        src = p.get("source_info") or {}
        fixes = ""
        if src.get("asset_id"):
            fixes = corrections(db, run["owner"], "page", src["asset_id"], src.get("page") or 1)
        elif src.get("recording_id"):
            fixes = corrections(db, run["owner"], "recording", src["recording_id"], src.get("segment") or 0)
    paragraphs = [source_text(src), attachment_prompt(run.get("attachment_context"))]
    paragraphs.extend(item["quote"] for item in refs)
    paragraphs.extend(item.get("content", "") for item in p.get("knowledge_context", []) if not item.get("unavailable"))
    material = bounded("\n".join(filter(None, paragraphs)), 4800)
    if not material and ((p.get("source_info") or {}).get("asset_id") or p.get("attachments") or p.get("knowledge_ids")):
        raise HTTPException(422, "还没读到这份材料的正文，请选一页有文字的课件。")
    return {"material": material, "relation": p.get("study_focus"), "ocr": (p.get("source_info") or {}).get("ocr", False),
            "history": [{"role": role, "text": text[:400]} for role, text in reversed(previous)],
            "request": run["text"] + ("\n个人校订，仅作资料，保留与原文的区别：" + fixes if fixes else "")}


def pick_step(run, prompt):
    p = run["payload"]
    req = p["guide_request"]
    options = {"evidence": (Literal[tuple(p["guide_pages"])], ...), "why": (Literal[""], "")}
    wanted = {"test": "quiz", "explain": "layers", "worked": "worked"}.get(req["mode"])
    skill = req.get("page_skill") or wanted
    if skill:
        options["skill"] = (Literal[skill], ...)
    # Only offer page handles from this turn. choose_step rechecks the actual page.
    schema = create_model("LocalDecision", __base__=Decision, **options)
    return local_model.complete(prompt + "\n本轮学生请求：" + run["text"][:2000]
        + "\n只选一项。focus 写要掌握的知识点，不重复原题，why 留空，不猜测学生的情况。"
        + "只输出 JSON，evidence 必须是本轮的原页编号。\n"
        + json.dumps(schema.model_json_schema(), ensure_ascii=False), schema)


def answer(run, lease, cancelled):
    key, p = run["id"], run["payload"]
    if p.get("guide_request"):
        with sessions() as db:
            prompt = guidance(db, run, int(time.time()))
            step = fast_step(db, run)
        if step:
            p["guide_step"] = step
        store.persist(key, lease, payload=p, dispatched=True)
        if not step and p.get("guide_pages"):
            decision = pick_step(run, prompt)
            with sessions() as db:
                choose_step(db, run["owner"], key, int(time.time()), decision)
        return ""
    data = context(run)
    store.persist(key, lease, "status", {"phase": "submitting"}, dispatched=True)
    if spec := p.get("practice"):
        data.update(request=spec.get("request") or run["text"], relation=spec.get("focus"),
                    exclude=list(spec.get("exclude", [])))
        schema, goal = schemas["quiz"]
        entries = []
        for i in range(spec["count"]):
            if cancelled():
                raise study_calls.Interrupted
            candidate = run_model(local_model.URL, run["owner"], "quiz",
                goal + "优先考查指定的 relation。注意保留条件。换一个角度，不得重复 exclude 中的问题。", schema, data)
            product = finalize_skill(local_model.URL, run["owner"], "quiz", candidate, data["material"])
            data["exclude"].append(product["question"])
            entries.append({"key": str(i), "product": product})
        store.persist(key, lease, "study_candidate", {"final": True, "entries": entries})
        return ""
    prompt = (
        "按 request 回答学习问题，优先讲清 relation 的条件，必要时举一个简短例子。"
        "以本轮 material 为依据，之前的对话仅用于理解追问。资料没有提及时明确指出，不能猜测课堂内容。"
        "不用工具，不能声称执行操作、保存文件或安排提醒。用简洁中文回答。"
        "answer 只写结论和理由，不要额外说明出自哪一节或第几页。出处由应用单独显示。"
        "quotes 针对不同结论分别选一条最短的原文依据，共零至两条。优先选不含公式的连续短句，逐字抄自 material，"
        "不改写，不加页码。无依据时返回空数组。\n"
        + json.dumps(data, ensure_ascii=False))
    if run["text"].startswith("【帮助·"):
        from learning.visual_study import levels
        level = run["text"].split("】")[0][4:]
        prompt += "\n请优先遵守帮助程度：" + levels.get(level, "")
        if level == "只给提示":
            prompt += "只提出一个贴近本题的引导问题，必须以问号结尾，不能包含直接答案。"
    result = local_model.complete(prompt, Reply)
    if not p.get("reference_pages") and not p.get("assessment_rule"):
        with sessions() as db:
            refs = citations(db, run, data["material"], result.quotes)
        if refs:
            store.persist(key, lease, payload={**p, "reference_pages": refs})
    if run["text"].startswith("【帮助·"):
        from learning.study_journal import limited
        return limited(result.answer, run["text"].split("】")[0][4:])
    return result.answer


async def turn(run, lease, cancelled, generate_step):
    key = run["id"]
    if run["dispatched"]:
        store.finish(key, lease, "interrupted", error="上次生成被中断，请重试。")
        return
    if (run.get("native_images") or (run["capability"] != "chat" and not run["payload"].get("practice"))):
        store.finish(key, lease, "failed", error="本地模型只支持文字学习与单选练习，请选择有正文的资料。")
        return
    try:
        text = await study_calls.run(answer, run, lease, cancelled, cancelled=cancelled, timeout=180)
        guided = await generate_step() if run["payload"].get("guide_request") else None
        if cancelled():
            store.finish(key, lease, "cancelled")
        else:
            store.finish(key, lease, "completed", text, guided=guided)
    except (httpx.HTTPError, ValueError, KeyError, study_calls.Interrupted):
        if cancelled():
            store.finish(key, lease, "cancelled")
        else:
            store.finish(key, lease, "failed", error="本地生成未完成，请换一段较短的资料重试。")


async def worker():
    while True:
        try:
            job = store.claim()
            if not job:
                await asyncio.sleep(.4)
                continue
            run, _ = store.load_execution(*job)
            with sessions() as db:
                binding = db.get(Binding, run["owner"])
                if not binding or not local_model.enabled(binding.qwenpaw) or run["capability"] == "schedule":
                    store.finish(*job, "failed", error="此操作需要团队服务。")
                    continue
            await execute(*job, local_turn=turn)
        except store.LeaseLost:
            continue
        except SQLAlchemyError as exc:
            logging.warning("Study worker will retry after %s", type(exc).__name__)
            await asyncio.sleep(2)
