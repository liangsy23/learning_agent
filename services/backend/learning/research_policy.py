"""Evidence and applicability constraints; no task-specific answer injection."""

RESEARCH_EVIDENCE_POLICY = (
    "研究质量要求：搜索摘要只是查找线索，不能当作已经打开原文的记录。重要论据应实际用web_fetch打开并阅读正文，"
    "只有该工具真实返回的正文才能声明已读取；摘要中的‘已访问’等文字也不是你的调用记录。"
    "检索命中、实际读到原文和自己的推导要分清。链接存在不证明原文支持结论；"
    "抓取失败或正文不可读时，换可读的可靠原文核查，仍无法核查就明确留下缺口，不声称已验证。"
    "操作步骤核对原文中的方向、适用设备与前提，不把某型号的做法扩展成全部设备的规则。"
    "定量误差、阈值与精度承诺必须有适用模型、推导或实际读到的支持；无法说明时不要给出保证。"
    "区分模型推导与实际观察；同一符号含义保持一致。"
    "摘要和写作不能擅自更改原始公式的变量定义，不能把近似或局部观察改写为严格或普遍结论。"
    "非平凡的数值示例与误差估算使用本轮实际可用的计算执行工具检验，代回方程并检查量纲、边界和适用区间；"
    "工具不可用时不要把手算标成已校验，也不要添加未经核算的精度保证。"
    "整理已有报告时仍需检查这些条件，旧报告的结论也可能有错，不为了沿用原文重复未经核实的建议。"
    "必要引用放在研究正文相应结论旁，避免堆砌无关来源和重复段落。"
)


def visible_progress(db, row):
    """Project only recorded milestones, never engine traces or credentials."""
    from sqlalchemy import select
    from .agent_schema import events
    from .terra import enabled
    from urllib.parse import urlsplit
    payload = row["payload"]
    if payload.get("semester"):
        from .semester import progress
        return progress(row)
    state = dict(scope=payload.get("research_scope", "web"), stage=row["state"],
                 effort="high" if enabled(row["owner"]) else "inherit",
                 materials=[], tools=[], partial=bool(row.get("cancel_requested")))
    state["materials"].extend(payload.get("knowledge_titles", []))
    state["materials"].extend(a["name"] for a in payload.get("attachments", []) if a.get("name"))
    source = payload.get("source") or {}
    if source.get("asset_id"):
        state["materials"].append("课件第 "+str(source.get("page", 1))+" 页")
    if source.get("recording_id"):
        state["materials"].append("课堂原声第 "+str(source.get("segment", 0)+1)+" 段")
    if payload.get("note_id"):
        state["materials"].append("选定笔记")
    records = db.execute(select(events.c.kind, events.c.data).where(
        events.c.run_id == row["id"], events.c.kind.in_(("tool", "status")))
        .order_by(events.c.id.desc()).limit(100)).all()
    for kind, data in reversed(records):
        if kind == "status" and isinstance(data.get("phase"), str):
            state["stage"] = data["phase"][:80]
        if kind != "tool" or data.get("state") not in ("failed", "done", "success"):
            continue
        name = data.get("name", "")
        if name not in ("web_search", "web_fetch", "rag_search", "exec"):
            continue
        meta = data.get("metadata") or {}
        host = ""
        if isinstance(meta.get("url"), str):
            try:
                host = urlsplit(meta["url"]).hostname or ""
            except ValueError:
                pass
        status = "失败" if data["state"] == "failed" else {
            "web_search":"检索返回，待核实", "web_fetch":"原文抓取返回，待核实",
            "rag_search":"材料检索返回", "exec":"计算返回"}[name]
        state["tools"].append(dict(name=name, status=status, host=host[:150]))
    return state


def local_materials(payload):
    """Only expose references already captured on the owned research run.

    Numbering must match the labels given to the author. URLs or file names in
    the returned prose never become navigation targets themselves.
    """
    source = payload.get("source") or {}
    result = []
    def add(label, origin, phrase):
        result.append({"label": label, "source": origin, "match": phrase, "marker": f"【本课依据{len(result)+1}】"})

    course = source.get("course_id")
    if source.get("asset_id"):
        page = source.get("page") or 1
        asset = {"asset_id": source["asset_id"], "page": page, "course_id": course}
        add(f"课件第 {page} 页", asset, f"第{page}页")
    if source.get("recording_id"):
        rec = {"recording_id": source["recording_id"], "segment": source.get("segment") or 0, "course_id": course}
        if source.get("link_id"):
            rec["link_id"] = source["link_id"]
        add(f"课堂原声第 {rec['segment']+1} 段", rec, "课堂原声")
    if payload.get("note_id"):
        add("选定笔记", {"note_id": payload["note_id"], "course_id":course}, "选定笔记")
    for item in payload.get("attachments", []):
        if not item.get("id") or item["id"] == source.get("asset_id"):
            continue
        name = str(item.get("name") or "本课附件")[:180]
        add(name, {"asset_id": item["id"], "page": 1, "name": name}, name)
    return result
