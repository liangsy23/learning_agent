"""Only confirmed native grades on the student's own course material enter follow-up."""
import time
import re
from datetime import datetime, timedelta
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert

from .advice_policy import lock_owner, settings
from .agent_schema import conversations, messages, runs
from .classroom_schema import courses, lessons, recordings, terms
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


def visible_grades(db, owner, stamp):
    return (select(attempts, courses.c.name.label("course_name"), terms.c.name.label("term_name")).select_from(attempts)
        .join(runs, runs.c.id == attempts.c.run_id).join(conversations, conversations.c.id == runs.c.conversation_id)
        .join(courses, courses.c.id == attempts.c.course_id).join(terms, terms.c.id == courses.c.term_id)
        .where(attempts.c.owner == owner, runs.c.owner == owner, conversations.c.owner == owner,
               courses.c.owner == owner, terms.c.owner == owner, conversations.c.archived.is_(False),
               attempts.c.graded_at <= stamp)
        .order_by(attempts.c.graded_at.desc(), runs.c.created.desc(), attempts.c.run_id))


def grade_excerpt(row, zone):
    return dict(date=datetime.fromtimestamp(row.graded_at, zone).date().isoformat(), topic=row.topic,
        question=row.prompt[:600], answer=row.learner_answer[:500], feedback=row.feedback[:600],
        correct=row.correct, independent=row.independent)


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
    sel = visible_grades(db, owner, run["created"] // 1000)
    if named:
        sel = sel.where(attempts.c.course_id.in_(named))
    else:
        sel = sel.where(or_(*(col.icontains(word, autoescape=True)
            for word in words[:4] for col in (attempts.c.topic,attempts.c.prompt))))
    rows = recent_per_group(db, sel, attempts.c.course_id)
    groups = {}
    for row in rows:
        if course_source(db, owner, row.source):
            groups.setdefault((row.course_name, row.term_name), []).append(row)
    if not groups:
        return {"mode":"no_match", "courses":[]}
    if len(groups) > 1:
        return {"mode":"choose_course", "courses":[{"name":n, "term":t} for n,t in groups]}
    (name, term), found = next(iter(groups.items()))
    zone = ZoneInfo(settings(db, owner).timezone)
    return {"mode":"matched", "course":name, "term":term, "attempts":[grade_excerpt(r,zone) for r in found[:6][::-1]]}


def recent_per_group(db, statement, partition):
    rank = func.row_number().over(partition_by=partition, order_by=(attempts.c.graded_at.desc(), runs.c.created.desc(),attempts.c.run_id))
    ranked = statement.order_by(None).add_columns(rank.label("sample_index")).subquery()
    return db.execute(select(ranked).where(ranked.c.sample_index <= 12)
        .order_by(ranked.c.sample_index, ranked.c.graded_at.desc(), ranked.c.run_id).limit(120)).mappings()


def exercise_signature(prompt):
    """Recognise a repeated numerical setup across plain text and native TeX cards."""
    plain = re.sub(r"\\(?:mathrm|text|mathit|mathbf)\{([^{}]+)\}", r"\1", prompt)
    for tex, symbol in ((r"\Omega", "Ω"), (r"\mu", "µ"), ("μ", "µ"), (r"\ ", " "), (r"\,", " ")):
        plain = plain.replace(tex, symbol)
    quantities = re.findall(r"(?<![a-zA-Z0-9_.])([-+−]?\d+(?:\.\d+)?)\s*([a-zA-ZΩµ°%]+)", plain)
    values = set()
    for number, unit in quantities:
        number = number.replace("−", "-").lstrip("+")
        values.add((number.rstrip("0").rstrip(".") if "." in number else number, unit))
    # A single shared value (e.g. room temperature) is too weak to identify a problem.
    if len(values) >= 2:
        return tuple(sorted(values))
    return " ".join(plain.split())


def transfer_examples(db, run, source):
    owner = run["owner"]
    sel = visible_grades(db,owner,run["created"] // 1000)
    if source:
        sel = sel.where(attempts.c.course_id != source["course_id"])
    material_key = func.coalesce(attempts.c.source["asset_id"].as_string(),attempts.c.topic)
    rows = recent_per_group(db, sel, (attempts.c.course_id,material_key))
    groups = {}
    for row in rows:
        material = row.source.get("asset_id") or row.topic
        groups.setdefault((row.course_id, material), []).append(row)
    zone = ZoneInfo(settings(db, owner).timezone)
    examples = []
    for records in groups.values():
        # An unresolved new error or a prompted answer is not an established
        # analogy. Preserve actual student reasoning and the original question.
        if records[0].correct is not True or not records[0].independent:
            continue
        mistakes = [row for row in records if row.correct is False and course_source(db, owner, row.source)]
        prior_errors = {exercise_signature(row.prompt) for row in mistakes}
        distinct = {}
        for row in records:
            if row.correct is not True:
                break
            signature = exercise_signature(row.prompt)
            if row.independent and signature not in prior_errors and signature not in distinct and course_source(db, owner, row.source):
                distinct[signature] = row
        if len(distinct) >= 2:
            sample = list(distinct.values())[:3]
            examples.append({"course":sample[0].course_name, "term":sample[0].term_name,
                "examples":[grade_excerpt(row,zone) for row in sample],
                "previous_mistakes":[grade_excerpt(row,zone) for row in mistakes[:2]]})
    return {"mode":"transfer", "demonstrated":examples[:6]}


def course_review(db, run):
    """Use scoped outcomes, a clarifying course choice or explicit personal transfer."""
    from .agent_recall import refers_to_history

    text = run["text"]
    if run["capability"] != "chat":
        return None
    asks_for_analogy = re.search(r"类比|连起来|联系起来|打个比方|作比方|旧知识.*解释|学过的.*解释", text)
    uses_personal_example = re.search(
        r"(?:我|本人)[^。！？]{0,20}(?:做过|做对过|做会过|学过)[^。！？]{0,36}(?:举例|解释|说明|对应|讲一下)", text)
    transfer = uses_personal_example or (asks_for_analogy and re.search(r"我|以前|上学期|学过|掌握|本人", text))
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
    rows = db.execute(visible_grades(db, owner, run["created"] // 1000).where(attempts.c.course_id == course_id)
        .limit(8)).mappings()
    zone = ZoneInfo(settings(db, owner).timezone)
    evidence = []
    for row in rows:
        if not course_source(db, owner, row.source):
            continue
        evidence.append(grade_excerpt(row,zone))
    return dict(course=db.scalar(select(courses.c.name).where(courses.c.id == course_id)),
                today=datetime.fromtimestamp(run["created"] / 1000, zone).date().isoformat(),
                attempts=evidence[::-1])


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
