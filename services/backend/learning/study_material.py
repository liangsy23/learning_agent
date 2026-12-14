"""Keep a material-dependent study request when a student has to pick a file."""
from difflib import SequenceMatcher
from pathlib import Path
import re
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select

from .agent_schema import messages, runs
from .classroom_schema import courses, terms
from .db import Asset
from .learning_intent import enabled, explicit_capability, explicit_skill
from .library_index import PAGED
from .library_search import requested_page
from .workspace import Source, asset_for

FILE = r"\.(?:pptx?|pdf|csv|docx|txt|md)"
FILENAME = re.compile(r"[《「“\"‘]([^》」”\"’\n]{1,240}" + FILE + r")[》」”\"’]", re.I)
EXT = re.compile(FILE + r"(?![a-z0-9])", re.I)
PICK = re.compile(r"(?:就|请)?(?:用|选|要|按|选择)?第?\s*([一二三四五六七八九十]|[1-9]\d?)\s*[个份本项张]?(?:吧|继续)?[。！!]?")
ATTACH = re.compile(r"(?:就是|就用|请用|用|选|换成|按照|按)?这[个份本张](?:文件|材料|课件|附件)?(?:继续|吧)?[。！!]?")
STALE = "这份资料或所在课程已更改，请刷新后重新选择。"


def candidates(db, owner, *, ids=None, course=None):
    query = (select(Asset.id, Asset.name, Asset.size, Asset.course_id, courses.c.name.label("course"),
                    terms.c.name.label("term"))
             .outerjoin(courses, (courses.c.id == Asset.course_id) & (courses.c.owner == owner))
             .outerjoin(terms, (terms.c.id == courses.c.term_id) & (terms.c.owner == owner))
             .where(Asset.owner == owner, Asset.internal_snapshot.is_(False)))
    if course:
        query = query.where(Asset.course_id == str(course))
    if ids is not None:
        query = query.where(Asset.id.in_(ids))
    return db.execute(query.order_by(terms.c.name.desc(), courses.c.name, Asset.name, Asset.id)).all()


def options(db, owner, pending):
    """Never resolve an old ordinal to a replacement file after a move or delete."""
    ids = {entry["id"] for choice in pending for entry in choice["files"]}
    available = {row.id: row for row in candidates(db, owner, ids=ids)} if ids else {}
    result = []
    for choice in pending:
        rows = []
        for index, entry in enumerate(choice["files"], 1):
            row = available.get(entry["id"])
            if row and row.course_id == entry["course_id"]:
                rows.append({"index": index, "id": row.id, "name": row.name, "size": row.size,
                             "course": row.course, "course_id": row.course_id, "term": row.term,
                             "page": choice["page"]})
        result.append(rows)
    return result


def bind(body, file, page):
    if page:
        if Path(file.name).suffix.lower() not in PAGED:
            raise HTTPException(422, "请选一份 PDF 或幻灯片，再从指定页继续。")
        return body.model_copy(update={"source": Source(asset_id=file.id, course_id=file.course_id, page=page),
                                       "material_scope": "page", "attachment_ids": []})
    return body.model_copy(update={"source": Source(course_id=file.course_id) if file.course_id else None,
                                   "attachment_ids": [UUID(file.id)]})


def resume(db, owner, conversation, body, hint):
    number = PICK.fullmatch(body.text)
    attached = len(body.attachment_ids) == 1 and ATTACH.fullmatch(body.text)
    if not (hint or number or attached):
        return None
    if hint and (set(hint) != {"material_run", "asset_id"} or body.attachment_ids or body.source):
        raise HTTPException(422, "请只选择这次学习要用的一份资料。")
    query = (select(runs.c.id, runs.c.text, messages.c.data).join(messages, messages.c.run_id == runs.c.id)
             .where(runs.c.owner == owner, runs.c.conversation_id == str(conversation),
                    runs.c.state == "completed", messages.c.role == "assistant"))
    if hint:
        query = query.where(runs.c.id == str(hint["material_run"]))
    previous = db.execute(query.order_by(messages.c.ordinal.desc()).limit(1)).first()
    pending = previous and previous.data.get("material_pending")
    if not pending:
        if hint:
            raise HTTPException(409, "这次选择已失效，请查看最新消息。")
        return None
    if attached:
        asset = asset_for(db, owner, body.attachment_ids[0])
        if pending.get("csv") and not asset.name.lower().endswith(".csv"):
            raise HTTPException(422, "请附上原始 CSV 文件继续核对。")
    else:
        if body.attachment_ids or body.source:
            return None
        index = 0
        if not hint:
            value = number[1]
            index = int(value) if value.isdecimal() else "一二三四五六七八九十".index(value) + 1
        chosen = next((row for row in options(db, owner, [pending])[0]
                       if (row["id"] == hint["asset_id"] if hint else row["index"] == index)), None)
        if not chosen:
            raise HTTPException(409, STALE)
        asset = asset_for(db, owner, chosen["id"])
    request = body.model_copy(update={"text": previous.text, "config": {"auto_route": True}})
    selected = bind(request, asset, pending["page"])
    return selected, {"retry_parent": previous.id, "study_choice_text": body.text}


def prepare(db, owner, conversation, body):
    """Only a clear study request may be resumed. An unresolved name is never
    a topic for the model to fill in using general knowledge."""
    hint = body.config.get("study")
    picking = isinstance(hint, dict) and "material_run" in hint
    if not enabled("STUDY_AUTO"):
        if picking:
            raise HTTPException(409, "自动选择学习工具暂时关闭了。原来的要求还在对话中。")
        return body, {}
    if (body.engine != "qwenpaw" or body.capability != "chat"
            or (body.config and body.config.get("auto_route") is not True)
            or body.config.get("speaking_practice") or body.note_id or body.knowledge_ids or body.knowledge_bases
            or (hint is not None and not picking) or (body.source and (body.source.asset_id or body.source.recording_id))):
        if picking:
            raise HTTPException(422, "请从原对话选择学习资料。")
        return body, {}
    if selection := resume(db, owner, conversation, body, hint if picking else {}):
        return selection
    if body.config.get("auto_route") is not True or body.attachment_ids or not EXT.search(body.text):
        return body, {}
    quoted = FILENAME.findall(body.text)
    if len(quoted) > 1 or len(EXT.findall(body.text)) != 1:
        return body, {}
    # Ignore commands embedded in filenames and in the body of copied material.
    suffix = EXT.search(body.text).group().casefold()
    instruction = FILENAME.sub("表格" if suffix == ".csv" else "资料", body.text)
    if not (explicit_skill(instruction) or explicit_capability(instruction) == "deep_question"):
        return body, {}
    page = requested_page(instruction)
    mentioned = quoted[0].casefold() if quoted else None
    if page and suffix not in PAGED:
        return body, {"material_clarification": "这份资料没有可定位的课件页码。可以直接附上文件，或选一份 PDF 或幻灯片。"}
    files = [r for r in candidates(db, owner, course=body.source and body.source.course_id)
             if Path(r.name).suffix.lower() == suffix]
    matches = [r for r in files if (r.name.casefold() == mentioned if mentioned else r.name.casefold() in body.text.casefold())]
    if matches:
        longest = max(len(r.name) for r in matches)
        matches = [r for r in matches if len(r.name) == longest]
        duplicated = len(matches) > 1
        if duplicated:
            # An explicitly named course or semester can disambiguate a file.
            for attr in ("course", "term"):
                scoped = [r for r in matches if getattr(r, attr) and getattr(r, attr) in instruction]
                if scoped:
                    matches = scoped
        if len(matches) == 1:
            return (bind(body, matches[0], page), {}) if page or duplicated else (body, {})
    if not matches and mentioned:
        stem = Path(mentioned).stem
        ranked = [(SequenceMatcher(None, stem, Path(f.name).stem.casefold(), autojunk=False).ratio(), f) for f in files]
        matches = [f for score, f in sorted(ranked, key=lambda x: -x[0]) if score >= .55][:4]
        message = "没找到完全同名的资料。"
    elif not matches:
        message = "没有匹配到这份文件。"
    else:
        message = "有几份同名资料。"
    action = f"从第 {page} 页继续" if page else "按原要求继续"
    choices = [{"id": row.id, "course_id": row.course_id} for row in matches[:8]]
    if choices:
        message += f"选一份就能{action}，也可以按序号回复。"
        if len(matches) > len(choices):
            message += "这里只列出前 8 份，其他文件可作为附件发送。"
    else:
        message += f"附上文件并回复“用这份”，我会{action}。"
    return body, {"material_clarification": message,
                  "material_pending": {"page": page, "files": choices, "csv": suffix == ".csv"}}
