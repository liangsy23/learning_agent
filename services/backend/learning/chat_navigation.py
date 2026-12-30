"""A small, read-only language for explicit requests to open study objects.

Only the current user's own command can produce an automatic navigation.
Messages, material text and generated HTML cannot submit workspace operations.
"""
from pathlib import Path
import re
from uuid import NAMESPACE_URL, uuid5

from fastapi import HTTPException
from sqlalchemy import select

from .advice_api import _stored_settings_map, _write_settings_map
from .agent_schema import messages
from .db import Asset
from . import workspace_context as wc


def remember(db, owner, source):
    from .advice_policy import lock_owner
    lock_owner(db, owner)
    data = _stored_settings_map(db, owner)
    recent = dict(data.get("reading_recent") or {})
    kind = "note" if source.get("note_id") else "recording" if source.get("recording_id") else "material"
    recent[kind] = source
    data["reading_recent"] = recent
    _write_settings_map(db, owner, data)


def intent(body):
    if not body.view_id or body.focus_epoch is None or body.capability != "chat" or body.config.get("study"):
        return None
    if body.method_state or body.config.get("speaking_practice") or len(body.text) > 220:
        return None
    text = re.sub(r"^(?:阿蓝[，, ]*)?(?:请你?|帮我|麻烦你?)? *", "", body.text.strip())
    if not re.match(r"打开|翻到|定位到?|跳到|回听|重听|播放|再听一遍|显示|圈出", text):
        return None
    if re.search(r"然后|并且|并(?:帮|解|说|分)|解释|如何|怎么|能否|可以吗|不要|不必|[?？]", text):
        return None
    if re.match(r"回听|重听|播放|再听一遍", text):
        kind = "recording"
    elif re.search(r"最近.*笔记|上次.*笔记", text):
        kind = "note"
    elif re.search(r"(?:刚才|最近|上次|这张|那张).*(?:图|成果|HTML)", text, re.I):
        kind = "html"
    elif text.startswith("圈出"):
        kind = "selection"
    elif re.search(r"课件|资料|讲义|教材|投影片|幻灯片|[页章]|\.pdf|\.pptx?|\.txt|\.md", text, re.I):
        kind = "material"
    else:
        return None
    return {"kind": kind, "view_id": body.view_id, "focus_epoch": body.focus_epoch}


def _current(db, owner, kind):
    settings = _stored_settings_map(db, owner)
    return (settings.get("reading_recent") or {}).get(kind) or (settings.get("reading_state") or {}).get("source") or {}


def _pick_material(db, run):
    from .library_search import requested_page
    from .attachment_material import requested_pages
    from .agent_knowledge import search_key
    from .workspace import asset_for
    owner, text, payload = run["owner"], run["text"], run["payload"]
    current = payload.get("source") or {}
    page = requested_page(text)
    # Do not silently open page one for a Chinese numeral or a request
    # naming two different pages. A single navigation can only land once.
    if not page and re.search(r"第\s*[一二两三四五六七八九十\d]+\s*[页张]", text):
        wanted = requested_pages(text, 99999)
        if len(wanted) != 1:
            raise HTTPException(422, "一次只能打开一页，请指定一个页码。")
        page = wanted.pop()
    if re.search(r"最近|上次|刚才", text):
        last = _current(db, owner, "material")
        if last.get("note_id") or not last.get("asset_id"):
            raise HTTPException(404, "还没有可继续阅读的课件。请先打开一份。")
        return asset_for(db, owner, last["asset_id"]), page or last.get("page", 1)
    query = select(Asset).where(Asset.owner == owner, ~Asset.internal_snapshot)
    if current.get("course_id"):
        query = query.where(Asset.course_id == current["course_id"])
    if payload.get("attachments"):
        query = query.where(Asset.id.in_([f["id"] for f in payload["attachments"]]))
    pool = [a for a in db.scalars(query) if Path(a.name).suffix.lower() in (".pdf", ".ppt", ".pptx", ".txt", ".md")]
    named = [(len(stem), a) for a in pool if len(stem := search_key(Path(a.name).stem)) >= 2 and stem in search_key(text)]
    # Separate the actual topic from filenames like 第三讲 or 传输线讲义.
    # A partial course name is useful when a file has a semester prefix.
    topic_request = re.search(r"(?:讲(?!义)(?:解|到)?|关于|包含|提到|介绍)([^讲]{2,}?)(?:的)?(?:那|这)一?页", text)
    if named:
        best = max(size for size,_ in named)
        pool = [a for size,a in named if size == best]
    elif topic_request and (title := search_key(re.sub(
            r"^.*?(?:打开|翻到|定位到?|跳到|显示)\s*", "", text[:topic_request.start()]))):
        matches = [a for a in pool if len(title)>=3 and title in search_key(Path(a.name).stem)]
        if matches:
            pool = matches
        elif current.get("asset_id") and title in ("这份课件","课件","当前课件","这份讲义","讲义"):
            pool = [a for a in pool if a.id == current["asset_id"]]
        else:
            pool = []
    elif current.get("asset_id"):
        pool = [a for a in pool if a.id == current["asset_id"]]
    elif not payload.get("attachments"):
        pool = [a for a in pool if any(t in search_key(text)
            for t in re.findall(r"[a-z]{3,}|[\u3400-\u9fff]{3,}", Path(a.name).stem.lower()))]
    if len(pool) != 1:
        raise HTTPException(409, "有多份同名课件，请附上要打开的那份。" if pool else "没找到唯一对应的课件，请附上文件或写出完整文件名。")
    asset = pool[0]
    if not page and re.search(r"那页|这页|讲.*页|关于.*页|讲.*的那一页", text):
        topic = topic_request.group(1) if topic_request else re.split(r"讲(?:解|到)?|关于|包含|提到|介绍", text)[-1]
        topic = re.sub(r"(?:的)?(?:那|这)一?页.*$", "", topic).strip()
        import os
        from .attachment_material import document
        try:
            entries, _, _ = document(db,asset,Path(os.environ["FILE_ROOT"])/asset.id,Path(asset.name).suffix.lower())
        except (ValueError,OSError,KeyError):
            raise HTTPException(422, "课件正文尚无法读取，请直接指定页码。") from None
        key = search_key(topic)
        found = [number for number, body in entries.items() if len(key)>=2 and key in search_key(body)]
        if not found:
            raise HTTPException(404, "在可读取的课件文字里没有定位到这个主题，请提供页码或原文关键词。")
        if len(found) > 1:
            locations = "、".join(map(str, sorted(found)[:5]))
            raise HTTPException(409, f"第 {locations} 页等多处都提到了这个主题，请指定要打开的页码。")
        page = found[0]
    return asset, page or 1


def _recording(db, owner, source):
    from .workspace import Source, resolve
    if not source.get("recording_id"):
        raise HTTPException(404, "还没有可回听的课堂片段，请先选一句原声。")
    data = resolve(db, owner, Source(recording_id=source["recording_id"], segment=source.get("segment",0),
                                    course_id=source.get("course_id")))
    return {k:data[k] for k in ("recording_id","segment","course_id","start_ms") if k in data}


def _history(db, run):
    stmt = select(messages.c.data).where(messages.c.conversation_id == run["conversation_id"],
        messages.c.run_id.is_distinct_from(run["id"]))
    if mid := run["payload"].get("quoted_message_id"):
        stmt = stmt.where(messages.c.id == mid)
    return db.scalars(stmt.order_by(messages.c.ordinal.desc()).limit(40))


def prepare(db, run):
    from .workspace import lookup, asset_for
    payload, owner = run["payload"], run["owner"]
    request = payload["navigation"]
    kind = request["kind"]
    if kind == "note":
        key = _current(db, owner, "note").get("note_id")
        if not key:
            raise HTTPException(404, "还没有最近查看或编辑过的笔记。")
        lookup(db, owner, key)
        payload["destination"] = {"kind":kind,"id":key}
        return "找到最近的笔记，可从这里重新打开。"
    if kind == "recording":
        source = payload.get("source") or {}
        if not source.get("recording_id"):
            source = next((s for data in _history(db, run)
                           if (s := (data.get("context") or {}).get("source") or {}).get("recording_id")), None)
        value = _recording(db, owner, source or _current(db, owner, kind))
        payload["destination"] = {"kind":kind,"id":value["recording_id"], **value}
        return "找到对应的原声片段，可在播放器中回听。"
    if kind == "html":
        for data in _history(db, run):
            for f in data.get("files", []):
                if Path(f["name"]).suffix.lower() in (".html",".htm"):
                    asset = asset_for(db, owner, f["id"])
                    payload["destination"] = {"kind":kind,"id":asset.id,"name":asset.name,"size":asset.size}
                    return "找到刚才的交互图。"
        raise HTTPException(404, "这段对话里没有找到可打开的 HTML 交互图。")
    if kind == "selection":
        ref = payload.get("workspace_ref") or next((ctx["workspace_ref"] for data in _history(db,run)
            if (ctx:=data.get("context") or {}).get("workspace_ref")), None)
        manifest, asset = wc.resolve_ref(db, owner, ref)
        if not manifest.get("selection"):
            raise HTTPException(422, "还没有框选区域，请先在原页选中要标记的范围。")
        snap = wc.reopen(db,owner,ref)
    else:
        asset, page = _pick_material(db, run)
        snap = wc.capture(db, owner, wc.SnapshotInput(view_id=request["view_id"], focus_epoch=request["focus_epoch"],
            target=wc.Material(kind="material", id=asset.id, page=page)))
    payload.update(prepared=True, workspace_ref=snap["workspace_ref"],
                   source={"asset_id":asset.id, "course_id":asset.course_id, "page":snap["target"]["page"]})
    return f"定位到《{asset.name}》第 {snap['target']['page']} 页。"


def destination(db, owner, target):
    from .workspace import lookup, asset_for
    if target["kind"] == "note":
        lookup(db, owner, target["id"])
        return {"note_id":target["id"]}
    if target["kind"] == "recording":
        return _recording(db,owner,target)
    if target["kind"] == "html":
        asset=asset_for(db,owner,target["id"])
        if not asset.name.lower().endswith((".htm",".html")):
            raise HTTPException(404, "原图已不可用")
        return {"asset_id":asset.id,"name":asset.name}
    raise HTTPException(404,"来源不可用")


def action(run):
    nav, target = run.payload["navigation"], run.payload["destination"]
    return {"run_id":run.id, "action_id":str(uuid5(NAMESPACE_URL, run.id+":navigate")),
            "view_id":nav["view_id"],"expected_focus_epoch":nav["focus_epoch"],
            "op":"open_"+target["kind"], "target":target, "explicit":True}


def project(db, owner, items):
    """Include at most one live, directly executable follow-up per reply."""
    from .reply_style import reply_text
    for item in items:
        if item["role"] != "assistant":
            continue
        data = item["data"]
        if any(product.get("mastery_question") for product in data.get("products", [])):
            data = item["data"] = {**data, "action_text":reply_text(item["text"],data)}
        ctx = data.get("context") or {}
        origin = data.get("study_source") or {}
        if (ctx.get("workspace_unavailable") or origin.get("changed") or origin.get("unavailable")
            or data.get("kind") == "question" or data.get("reminders")):
            continue
        option = None
        if target := ctx.get("destination"):
            try:
                source = destination(db,owner,target)
            except HTTPException:
                item["data"] = {**data,"context":{"workspace_unavailable":True}}
                continue
            option = {"source":source,"label":{"note":"查看笔记","recording":"回听原声","html":"打开交互图"}[target["kind"]]}
        elif data.get("study_receipt") and data.get("study_prompt"):
            option = {"label":"再练一道","activity_id":data["study_receipt"]}
        elif origin.get("recording_id"):
            try:
                option = {"label":"回听原声","source":_recording(db,owner,origin)}
            except HTTPException:
                continue
        if option:
            item["data"] = {**data, "next_action": option}
