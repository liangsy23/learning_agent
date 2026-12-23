"""Only confirmed native grades on the student's own course material enter follow-up."""
import time
import re
from datetime import datetime, timedelta
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from .advice_policy import lock_owner, settings
from .agent_schema import messages, runs
from .classroom_schema import courses, lessons, recordings
from .db import Asset
from .followup_schema import attempts, practices, recommendations


def due_after(db, owner, stamp, days):
    zone = ZoneInfo(settings(db, owner).timezone)
    midnight = datetime.fromtimestamp(stamp, zone).replace(hour=0, minute=0, second=0, microsecond=0)
    return int((midnight + timedelta(days=days)).timestamp())


def course_source(db, owner, raw):
    if not isinstance(raw, dict):
        return None
    course_ids = {str(raw["course_id"])} if raw.get("course_id") else set()
    if raw.get("asset_id"):
        asset = db.execute(select(Asset.course_id).where(
            Asset.id == str(raw["asset_id"]), Asset.owner == owner)).first()
        if not asset:
            return None
        if asset.course_id:
            course_ids.add(asset.course_id)
    if raw.get("recording_id"):
        course_id = db.scalar(select(lessons.c.course_id).select_from(
            recordings.join(lessons, recordings.c.lesson_id == lessons.c.id)).where(
                recordings.c.id == str(raw["recording_id"]), recordings.c.owner == owner, lessons.c.owner == owner))
        if not course_id:
            return None
        course_ids.add(course_id)
    if len(course_ids) != 1:
        return None
    course_id = course_ids.pop()
    if not db.scalar(select(courses.c.id).where(courses.c.id == course_id, courses.c.owner == owner)):
        return None
    return {**raw, "course_id": course_id}


def question_origin(db, run, question_id):
    rows = db.execute(select(messages.c.data, runs.c.payload).select_from(
        messages.join(runs, runs.c.id == messages.c.run_id)).where(
            messages.c.conversation_id == run["conversation_id"], messages.c.role == "assistant",
            runs.c.owner == run["owner"], runs.c.id != run["id"])
        .order_by(messages.c.ordinal.desc()))
    for data, payload in rows:
        for product in data.get("products", []):
            question = product.get("mastery_question") or {}
            if question.get("question_id") == question_id:
                return question, course_source(db, run["owner"], payload.get("source"))
    return None, None


def review_items(db, run):
    from . import attempt_evidence as evidence
    owner = run["owner"]
    kinds = ("quiz", "mastery", "probe", "experiment") if evidence.enabled(db, owner) else ("mastery",)
    return [x for x in evidence.project(db, owner, at_ms=run["created"], kinds=kinds)
            if x["course_id"] and x["state"] != "disputed"]


def grade_excerpt(item, zone):
    return dict(date=datetime.fromtimestamp(item["answered_at_ms"]/1000, zone).date().isoformat(),
                topic=item.get("topic") or item["label"], question=item["question"][:900],
                answer=item["answer"][:600], reason=item.get("reason", "")[:600],
                feedback=item.get("feedback", "")[:700], correct=item["correct"],
                independent=item["state"] == "independent", state=item["state"])


def find_previous_course(db, run, query):
    owner = run["owner"]
    # A course named even without a selected document is a stronger reference
    # than a term shared by multiple subjects.
    catalog = db.execute(select(courses.c.id,courses.c.name).where(courses.c.owner == owner))
    named = {row.id for row in catalog if row.name in query}
    words = re.findall(r"[“「\"《]([^”」\"》]{2,40})[”」\"》]", query)
    if not words:
        words = re.findall(r"(?:那道|那个|关于)([\w\-]{2,14}?)(?:这?道?题|问题|概念|怎么|当时|[，。？?])", query)
    if not named and not words:
        return None
    groups = {}
    for item in review_items(db, run):
        text = " ".join((item.get("topic") or "", item["question"], item["label"])).casefold()
        if (item["course_id"] in named if named else any(w.casefold() in text for w in words)):
            groups.setdefault(item["course_id"], []).append(item)
    if not groups:
        return {"mode": "no_match", "courses": []}
    if len(groups) > 1:
        return {"mode": "choose_course", "courses": [
            {"name": rows[0]["course"], "term": rows[0]["term"]} for rows in groups.values()]}
    found = next(iter(groups.values()))
    zone = ZoneInfo(settings(db, owner).timezone)
    return {"mode": "matched", "course": found[0]["course"], "term": found[0]["term"],
            "attempts": [grade_excerpt(r, zone) for r in found[:6][::-1]]}


def exercise_signature(prompt):
    from .learning_skills import exercise_signature as signature
    return signature(prompt)


def transfer_examples(db, run, source):
    from .personal_teaching import transfer
    return transfer(db, run, source)


def course_review(db, run):
    """Use scoped outcomes, a clarifying course choice or explicit personal transfer."""
    from .agent_recall import refers_to_history

    text = run["text"]
    if run["capability"] != "chat":
        return None
    from . import attempt_evidence as evidence
    from .personal_teaching import decide, teaching_context
    from .study_progress import restricted

    owner = run["owner"]
    if (run["payload"].get("assessment_rule") or not evidence.personal_history(db, owner)
            or restricted(db, owner, int(time.time()))):
        return None
    asks_for_analogy = re.search(r"类比|连起来|联系起来|打个比方|作比方|旧知识.*解释|学过的.*解释", text)
    uses_personal_example = re.search(
        r"(?:我|本人)[^。！？]{0,20}(?:做过|做对过|做会过|学过)[^。！？]{0,36}(?:举例|解释|说明|对应|讲一下)", text)
    transfer = uses_personal_example or (asks_for_analogy and re.search(r"我|以前|上学期|学过|掌握|本人", text))
    if not transfer and (plan := decide(db, run)):
        return dict(mode="transfer", teaching=teaching_context(plan), dependencies=plan["dependencies"])
    if not transfer and not re.search(
            r"错|题|练|掌握|卡在|卡住|没懂|没听懂|修正|复习|作答|批改|mistake|exercise|practice|understand", text, re.I):
        return None
    review = refers_to_history(text) or re.search(
        r"那(次|天|道)|当时|原答|重新核对|复盘|(?:周|星期|礼拜)[一二三四五六日天].{0,12}(?:说过?|练过?|做过?|答过?|错过?)", text)
    if not review and not transfer:
        return None
    owner = run["owner"]
    source = course_source(db, owner, run["payload"].get("source"))
    if run["payload"].get("source") and not source:
        return None
    if transfer:
        return transfer_examples(db,run,source)
    if not source:
        return find_previous_course(db,run,text)
    course_id = source["course_id"]
    zone = ZoneInfo(settings(db, owner).timezone)
    items = [x for x in review_items(db, run) if x["course_id"] == course_id][:8]
    records = [grade_excerpt(x, zone) for x in reversed(items)]
    return dict(course=db.scalar(select(courses.c.name).where(courses.c.id == course_id)),
                today=datetime.fromtimestamp(run["created"] / 1000, zone).date().isoformat(), attempts=records)


def record_grade(db, run, products, graded_at=None):
    submitted = run["payload"].get("mastery_answer") or {}
    question_id = submitted.get("question_id")
    if not question_id or run["engine"] != "deeptutor" or run["capability"] != "mastery_path":
        return
    grade = next((p["mastery_grade"] for p in products
                  if isinstance(p.get("mastery_grade"), dict)
                  and p["mastery_grade"].get("question_id") == question_id
                  and p["mastery_grade"].get("final", True) is True), None)
    if not grade:
        return
    correct = grade.get("is_correct")
    partial = correct is None and grade.get("result") == "partial"
    if type(correct) is not bool and not partial:
        return
    question, source = question_origin(db, run, question_id)
    if not source:
        return
    objective = question.get("objective")
    objective = objective if isinstance(objective, dict) else {}
    topic = (objective.get("name") or question.get("prompt") or "课堂练习").strip()[:120]
    owner = run["owner"]
    stamp = int(time.time()) if graded_at is None else graded_at
    independent = grade.get("independent") is True
    hint = grade.get("hint_used") is True or question.get("hint_used") is True
    solution = grade.get("solution_shown") is True or question.get("solution_shown") is True
    assistance = ("solution" if solution else "hint" if hint else "none" if independent else
                  "hint" if grade.get("independent") is False else "unknown")
    independent = independent and not hint and not solution
    grade_meta = dict(
        assistance=assistance, version=question.get("version", 1),
        timing="before" if hint or solution else "unknown",
        reason=str(submitted.get("reason") or "")[:2000])
    lock_owner(db, owner)
    attempt = db.scalar(insert(attempts).values(
        run_id=run["id"], owner=owner, course_id=source["course_id"], source=source,
        question_id=question_id, topic=topic, prompt=question.get("prompt") or topic,
        learner_answer=submitted.get("text") or run["text"], feedback=grade.get("feedback") or "",
        correct=correct, independent=independent, graded_at=stamp,
    ).on_conflict_do_nothing().returning(attempts.c.run_id))
    if not attempt:
        return
    from .teaching_schema import native_detail
    db.execute(native_detail.insert().values(run_id=attempt, owner=owner, data=grade_meta))
    practice = db.scalar(select(practices.c.recommendation_id).where(
        practices.c.conversation_id == run["conversation_id"]))
    if partial and not practice:
        # Incomplete reasoning on the original exercise is not a wrong answer.
        return
    key = practice or str(uuid5(NAMESPACE_URL,
        f"alan:mastery:{owner}:{source['course_id']}:{run['conversation_id']}:{objective.get('id') or question_id}"))
    row = db.execute(select(recommendations).where(recommendations.c.id == key,
        recommendations.c.owner == owner).with_for_update()).mappings().first()
    if not row:
        if correct is False and not practice:
            db.execute(recommendations.insert().values(id=key, owner=owner, evidence_id=attempt,
                state="available", available_at=due_after(db, owner, stamp, 1)))
        return
    if row.state == "ignored" or (practice and
            (row.practice_id != run["conversation_id"] or row.state != "practicing")):
        return
    # Explicit appointments and an exercise already opened by the student retain
    # their current state if another answer arrives from the original chat.
    if not practice and row.state in ("scheduled", "practicing"):
        return
    streak = row.correct_streak + 1 if correct and independent else 0
    changes = dict(state="available", correct_streak=streak,
        available_at=due_after(db, owner, stamp, (1, 3, 7, 14)[min(streak, 3)]))
    if correct is False:
        changes["evidence_id"] = attempt
    if practice:
        if partial:
            # The native card is final. Let an explicitly requested retry start
            # a fresh variation while keeping this partial attempt in history.
            changes["available_at"] = stamp
        changes.update(practice_id=None, reviewed_id=run["conversation_id"], goal_id=None)
        if row.goal_id:
            from .advice_api import _stored_settings_map, _write_settings_map
            store = _stored_settings_map(db, owner)
            for goal in store.get("goals", []):
                if goal.get("id") == row.goal_id:
                    goal["completed"] = True
            _write_settings_map(db, owner, store)
    db.execute(update(recommendations).where(recommendations.c.id == key).values(**changes))
