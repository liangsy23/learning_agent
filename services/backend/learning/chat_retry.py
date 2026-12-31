"""Public failure reasons and safe, in-place retries of the current question."""
from sqlalchemy import select
from .agent_schema import events, messages, runs
from .reply_style import public_error


def failure_hint(error):
    # Only allow known categories from the native service into the UI.
    text = str(error).lower()
    if any(k in text for k in ("credit_balance_exhausted", "insufficient_quota",
                              "no credits remaining", "insufficient balance", "billing_hard_limit")):
        return "模型服务额度不足，请稍后重试。"
    if "rate_limit" in text or "too many requests" in text:
        return "模型请求过多，稍后再试。"
    if "context_length_exceeded" in text or "maximum context length" in text:
        return "对话内容过长，请在新对话中缩短问题。"
    if "timeout" in text or "timed out" in text:
        return "等待模型回复超时。"
    if any(k in text for k in ("connection error", "service_unavailable", "server_error", "connection refused")):
        return "暂时连不上模型服务。"
    return ""


def reason(error, state):
    if state == "interrupted":
        return "回复中断了，已保留原问题。"
    if not error or error == "原生任务未完成":
        return "模型服务没有返回答案。"
    return failure_hint(error) or public_error(error)


def eligible(run):
    # Never resubmit actions such as writing a note, grading or starting an exam.
    return (run.engine == "qwenpaw" and run.capability == "chat"
            and run.state == "failed" and not run.cancel_requested and not run.answer
            and not run.payload.get("config")
            and not any(run.payload.get(k) for k in (
                "navigation", "practice", "exam_ref", "profile_edit", "rest_receipt", "lesson_change",
                "study_action", "assessment_rule", "study_skill", "study_product", "method_state",
                "background_research", "mastery_answer", "mastery_skip", "semester", "guide_request",
                "exam", "exam_turn", "study_choice_text", "line_state", "speaking_practice", "method")))


_SETUP = ("queued", "status", "terminal", "native_error")


def replay_safe(db, run):
    return eligible(run) and not db.scalar(select(events.c.id).where(
        events.c.run_id == run.id, events.c.kind.not_in(_SETUP)).limit(1))


def latest(db, conversation):
    return db.execute(select(messages).where(messages.c.conversation_id == conversation)
                      .order_by(messages.c.ordinal.desc()).limit(1)).mappings().first()


def project(db, owner, conversation, items):
    """Fold adjacent unanswered copies only. Preserve stored rows and search anchors."""
    ids = {m["run_id"] for m in items if m["role"] == "user" and m["data"].get("can_restore")}
    if not ids:
        return items
    attempts = {r.id: r for r in db.execute(select(
        runs.c.id, runs.c.state, runs.c.error, runs.c.engine, runs.c.capability,
        runs.c.payload, runs.c.cancel_requested, runs.c.answer
    ).where(runs.c.owner == owner, runs.c.conversation_id == conversation, runs.c.id.in_(ids))).mappings()}
    unsafe = set(db.scalars(select(events.c.run_id).where(events.c.run_id.in_(ids),
                 events.c.kind.not_in(_SETUP))))
    last = latest(db, conversation)
    result = []
    for i, message in enumerate(items):
        run = attempts.get(message["run_id"])
        data = message["data"]
        if run and message["role"] == "user" and data.get("can_restore"):
            if run.state not in ("failed", "interrupted"):
                message["data"] = {k: v for k, v in data.items() if k != "can_restore"}
                result.append(message)
                continue
            safe = run.id not in unsafe and eligible(run)
            if safe and i + 1 < len(items):
                other = items[i + 1]
                if (other["role"] == "user" and other["text"] == message["text"]
                        and 0 <= other["created"] - message["created"] <= 300000
                        and not data.get("files") and not other["data"].get("files")
                        and set(data.get("context") or {}) <= {"help_level", "reasoning_effort"}
                        and data.get("context") == other["data"].get("context")
                        and not other["data"].get("reply_to")):
                    continue
            message["data"] = {**data, "failure_reason": reason(run.error, run.state),
                                "can_retry": bool(safe and last and message["id"] == last.id)}
        result.append(message)
    return result
