"""Bounded handoff with explicit pointers to complete native artifacts."""
from .agent_native import public_products


def report_catalog(db, conversation, scope=None):
    from sqlalchemy import select
    from .agent_schema import in_course, messages, runs
    import re
    query = select(messages.c.id, messages.c.text, messages.c.data).where(
        messages.c.conversation_id == conversation,
        messages.c.role == "assistant", messages.c.data["products"].is_not(None))
    if scope:
        query = query.join(runs,runs.c.id==messages.c.run_id).where(in_course(scope))
    rows = db.execute(query.order_by(messages.c.ordinal.desc()).limit(50)).mappings()
    output = []
    for row in rows:
        if not any("research_report" in p for p in row.data.get("products", [])):
            continue
        title = re.search(r"^#\s+(.+)$", row.text, re.MULTILINE)
        output.append({"message_id": row.id, "title": title.group(1)[:160] if title else "研究报告", "read_tool": "learning_report"})
        if len(output) == 10:
            break
    return output


def prepare_report(db, run):
    """Resolve an unambiguous explicit full-report request before inference.

    This is application source loading, recorded separately from native tools.
    It does not pretend that the model called learning_report.
    """
    import hashlib
    import re
    from sqlalchemy import select
    from .agent_schema import messages, conversations
    from .agent_reports import report_document
    if not re.search(r"(?:完整|全文|读取|阅读|读).{0,10}报告|报告.{0,10}(?:完整|全文|读取|阅读)", run["text"]):
        return None
    from .agent_schema import course_scope
    reports = report_catalog(db, run["conversation_id"],course_scope(run.get("payload") or {}))
    # Do not guess which report the user means when there is more than one.
    if len(reports) != 1:
        return None
    row = db.execute(select(messages).join(conversations, messages.c.conversation_id == conversations.c.id).where(
        conversations.c.id == run["conversation_id"], conversations.c.owner == run["owner"],
        messages.c.id == reports[0]["message_id"])).mappings().first()
    if row is None:
        return None
    document = report_document(row.text)
    if len(document["markdown"]) > 96000:
        return None  # Larger reports remain available through paged reading.
    return {"message_id": row.id, "sha256": hashlib.sha256(row.text.encode()).hexdigest(),
            "title": document["title"], "markdown": document["markdown"], "complete": True}


def handoff_message(row, hidden_files=()):
    item = {"id": row["id"], "role": row["role"], "text": row["text"]}
    if len(item["text"]) > 12000:
        from .attachment_material import bounded
        item.update(text=bounded(item["text"], 12000), text_truncated=True,
                    read_tool="learning_conversation", text_length=len(row["text"]))
    from .agent_files import visible_files
    data = visible_files(row["data"], hidden_files)
    for key in ("context", "files"):
        if data.get(key):
            item[key] = data[key]
    if data.get("products"):
        products = public_products([{"metadata": p} for p in data["products"]])
        for product in products:
            if product.get("visualization"):
                visual = product["visualization"]
                product["visualization"] = {"render_type": visual.get("render_type"), "presentation": visual.get("presentation"), "artifact_message_id": row["id"]}
            if product.get("research_report") is not None:
                product["research_report"] = {"message_id": row["id"], "read_tool": "learning_report"}
        item["learning"] = products
    return item
