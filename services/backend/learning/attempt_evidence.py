"""Read-through projection of authorized, immutable answers. All clocks here are ms."""
import time
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import and_, or_, select
from sqlalchemy.dialects.postgresql import insert

from .advice_schema import preferences
from .agent_schema import conversations, readable_payload, runs
from .classroom_schema import courses, lessons, terms
from .db import Asset, Binding
from .evidence_schema import changes, checks
from .followup_schema import attempts
from .learning_skills import describe, digest
from .study_progress import authorized, restricted
from .workspace_schema import activities, notes


def personal_history(db, owner):
    prefs = db.scalar(select(preferences.c.settings).where(preferences.c.owner == owner)) or {}
    return prefs.get("personal_history") is not False


def enabled(db, owner):
    # First-party course evidence follows the student's own permission. The
    # optional native recall service controls a separate cross-chat mirror.
    return personal_history(db, owner)


def access(db, owner):
    return enabled(db, owner) and not restricted(db, owner, int(time.time()))


def visible_sources(db, owner, sources, *, activity_summary=False):
    """Batch re-resolve ownership, assignment, cancellation and immutable file revisions."""
    catalog = {r.id: (r.name, r.term) for r in db.execute(select(
        courses.c.id, courses.c.name, terms.c.name.label("term")).join(
        terms, courses.c.term_id == terms.c.id).where(courses.c.owner == owner, terms.c.owner == owner))}
    keys = {s[k] for s in sources for k in ("asset_id", "attachment_id") if s.get(k)}
    files = {f.id: f for f in db.execute(select(Asset.id, Asset.course_id, Asset.lesson_id, Asset.name)
             .where(Asset.owner == owner, ~Asset.internal_snapshot, Asset.id.in_(keys)))} if keys else {}
    ids = {s["lesson_id"] for s in sources if s.get("lesson_id")} | {
        f.lesson_id for f in files.values() if f.lesson_id}
    live = {r.id: r.course_id for r in db.execute(select(lessons.c.id, lessons.c.course_id).where(
        lessons.c.owner == owner, ~lessons.c.cancelled, lessons.c.id.in_(ids)))} if ids else {}
    note_ids = {s["note_id"] for s in sources if s.get("note_id")}
    bound = set()
    if note_ids:
        # Legacy local activity counts require no remote content. Never send
        # detached notes or answers to personal recall, even with no binding.
        allowed = notes.c.origin == Binding.deeptutor
        if activity_summary:
            allowed = or_(allowed, notes.c.origin == "local")
        bound = set(db.scalars(select(notes.c.id).outerjoin(Binding, Binding.owner == notes.c.owner).where(
            notes.c.id.in_(note_ids), notes.c.owner == owner, allowed)))
    for source, (valid, cid, name) in zip(sources, authorized(db, owner, sources, catalog)):
        lesson = source.get("lesson_id")
        if source.get("note_id") and source["note_id"] not in bound:
            valid = False
        if lesson and (lesson not in live or live[lesson] != cid):
            valid = False
        for field in ("asset_id", "attachment_id"):
            if not (key := source.get(field)):
                continue
            entry = files.get(key)
            if (not entry or (cid and field == "asset_id" and entry.course_id != cid)
                    or (entry.lesson_id and (entry.lesson_id not in live or
                        (lesson and entry.lesson_id != lesson)))):
                valid = False
        if source.get("file_revision") and source["file_revision"] != source.get("asset_id"):
            valid = False
        if not valid:
            yield None
        else:
            title, term = catalog.get(cid, (None, None))
            result = dict(course_id=cid, course=title, term=term, location=name)
            if source.get("asset_id"):
                result["asset_name"] = files[source["asset_id"]].name
            yield result


def location(source):
    fields = ("course_id", "lesson_id", "asset_id", "file_revision", "attachment_id", "page", "note_id",
              "note_revision", "recording_id", "segment", "start_ms", "mark_id", "link_id", "action",
              "changed", "unavailable")
    return {k: source[k] for k in fields if source.get(k) is not None}


def valid_run(owner, ref, *, completed=True):
    query = select(runs.c.id).select_from(runs.join(conversations, and_(
        conversations.c.id == runs.c.conversation_id, conversations.c.owner == owner))).where(
        runs.c.owner == owner, runs.c.id == ref, ~conversations.c.archived,
        readable_payload()["assessment_rule"].as_string().is_(None))
    if completed:
        query = query.where(runs.c.state == "completed")
    return query.exists()


def quiz_assistance(assistance, timing, help_count):
    """C-only receipts predate the explicit P4 assistance fields."""
    if help_count:
        return (assistance if assistance in ("guess", "solution") else "hint"), "before"
    return assistance, timing


def quiz_rows(db, owner, at_ms, key=None, since=0):
    a = activities.c
    stmt = select(a.id, a.product, a.answer, a.answered_at, a.source, a.reflection, a.variant_of).where(
        a.owner == owner, a.kind == "quiz", a.answered_at.between(since, at_ms),
        or_(a.origin_run.is_(None), valid_run(owner, a.origin_run)))
    if key:
        stmt = stmt.where(a.id == key)
    for row in db.execute(stmt):
        ans, product = row.answer or {}, row.product
        choice = ans.get("choice")
        if (type(choice) is not int or type(ans.get("correct")) is not bool
                or not 0 <= choice < len(product.get("options", []))):
            continue
        version = product.get("version", 1)
        if ans.get("version", version) != version:
            continue
        assistance, timing = quiz_assistance(ans.get("assistance", "unknown"),
                                             ans.get("assistance_timing", "unknown"), ans.get("help_count"))
        yield dict(id="quiz:" + row.id, kind="quiz", reference=row.id, source=location(row.source),
                   question=product.get("question", ""), answer=ans.get("selected") or product["options"][choice],
                   reason=ans.get("reason", ""), correct=ans["correct"], answered_at_ms=row.answered_at,
                   variant_of=row.variant_of, version=version, correction=row.reflection,
                   assistance=assistance, assistance_at=ans.get("assistance_at"), assistance_timing=timing,
                   feedback=product.get("explanation", ""))


def mastery_rows(db, owner, at_ms, key=None, since=0):
    a = attempts.c
    # Native grades can be final even when the subsequent feedback stream was interrupted.
    from .teaching_schema import native_detail
    d = native_detail.c
    stmt = select(attempts, d.data).outerjoin(native_detail, and_(d.run_id == a.run_id, d.owner == owner)).where(
                                  a.owner == owner, a.graded_at.between((since + 999)//1000, at_ms // 1000),
                                  valid_run(owner, a.run_id, completed=False))
    if key:
        stmt = stmt.where(a.run_id == key)
    for row in db.execute(stmt).mappings():
        info = row.data or {}
        yield dict(id="mastery:" + row.run_id, kind="mastery", reference=row.run_id,
                   source=location(row.source), question=row.prompt, topic=row.topic, answer=row.learner_answer,
                   reason=info.get("reason", ""), correct=row.correct, answered_at_ms=row.graded_at * 1000,
                   feedback=row.feedback, version=info.get("version", 1),
                   assistance=info.get("assistance", "none" if row.independent else "unknown"),
                   assistance_at=info.get("assistance_at"), assistance_timing=info.get("timing", "unknown"))


def record_check(db, *, owner, course, run_id, kind, instance, source, record, at_ms):
    """Only call with a server-computed result and a published operation, never a request body."""
    skill = record["skill_id"]
    key = str(uuid5(NAMESPACE_URL, f"alan:check:{owner}:{kind}:{instance}:{skill}"))
    db.execute(insert(checks).values(id=key, owner=owner, course_id=course, run_id=run_id, kind=kind,
        instance=instance, skill_id=skill, source={**location(source), "course_id":course},
        record=record, at_ms=at_ms).on_conflict_do_nothing())
    return f"{kind}:{key}"


def check_rows(db, owner, at_ms, key=None, since=0):
    a = checks.c
    stmt = select(checks).where(a.owner == owner, a.at_ms.between(since, at_ms),
                                or_(a.run_id.is_(None), valid_run(owner, a.run_id)))
    if key:
        stmt = stmt.where(a.id == key)
    for row in db.execute(stmt).mappings():
        yield {**row.record, "id":row.kind + ":" + row.id, "kind":row.kind, "reference":row.id,
               "source":location(row.source), "answered_at_ms":row.at_ms}


def latest_feedback(original, edit):
    original = original or {}
    if not edit or not edit.correction:
        return original
    # An unrelated reflection must not reactivate explicitly withdrawn history.
    if edit.correction.get("kind") == "withdraw" or edit.correction.get("at", 0) >= original.get("at", 0):
        return edit.correction
    return original


def interpretation(correct, assistance, timing, correction):
    """Timing is relative to the locked first answer. A later debrief cannot spoil it."""
    flag = (correction or {}).get("kind", "clear")
    if flag in ("disputed", "withdraw"):
        return "withdrawn" if flag == "withdraw" else flag
    if correct is None:
        return "partial"
    if flag == "guess" or assistance == "guess":
        return "guess"
    if flag in ("hint", "solution") and correction.get("timing") != "after":
        return "assisted"
    if assistance in ("hint", "solution") and timing != "after":
        return "assisted"
    return "independent" if assistance == "none" else "unknown"


def evidence_for(db, owner, *, at_ms=None, skill_id=None, key=None, include_withdrawn=False):
    if not access(db, owner):
        return []
    return project(db, owner, at_ms=at_ms, skill_id=skill_id, key=key, include_withdrawn=include_withdrawn)


def project(db, owner, *, at_ms=None, skill_id=None, key=None, include_withdrawn=False, since=0,
            kinds=("quiz", "mastery", "probe", "experiment")):
    """Full history for an already authorized purpose. Filter skills before limiting any view."""
    stamp = at_ms if at_ms is not None else time.time_ns() // 1_000_000
    ref = key.partition(":")[2] if key else None
    data = []
    for read in (quiz_rows, mastery_rows, check_rows):
        if read is quiz_rows and "quiz" not in kinds or read is mastery_rows and "mastery" not in kinds:
            continue
        if read is check_rows and not {"probe","experiment"}.intersection(kinds):
            continue
        for item in read(db, owner, stamp, ref, since):
            if item["kind"] not in kinds or (key and item["id"] != key):
                continue
            if not item.get("skill_id"):
                item.update(describe(item["question"], item.get("topic")))
            if skill_id and item["skill_id"] != skill_id:
                continue
            data.append(item)
    if not data:
        return []
    stmt = select(changes).where(changes.c.owner == owner)
    if key:
        stmt = stmt.where(changes.c.evidence_id == key)
    edits = {r.evidence_id:r for r in db.execute(stmt)}
    records = []
    for item, origin in zip(data, visible_sources(db, owner, [i["source"] for i in data])):
        if not origin:
            continue
        if name := origin.pop("asset_name", None):
            item["source"]["name"] = name
        item.update(origin)
        edit = edits.get(item["id"])
        correction = latest_feedback(item.get("correction"), edit)
        item.update(correction=correction, revision=edit.revision if edit else 0,
                    pinned=bool(edit and edit.pinned))
        state = interpretation(item["correct"], item.get("assistance"), item.get("assistance_timing"), correction)
        if state == "withdrawn" and not include_withdrawn:
            continue
        item["state"] = state
        verified = {k:v for k,v in item.items() if k not in ("pinned", "revision")}
        item["fingerprint"] = digest({**verified, "source":location(item["source"])})
        records.append(item)
    return sorted(records, key=lambda x:(x["answered_at_ms"],x["id"]), reverse=True)


def next_steps(items, limit=5):
    """A fresh result for the same operation can supersede an earlier mistake."""
    latest = {}
    for item in items:
        if item["state"] in ("disputed", "withdrawn"):
            continue
        group = item["family"] if item["skill_id"] != "unknown" else item.get("variant_of") or item["id"]
        latest.setdefault((item["course_id"], group), item)
    return [x["label"] for x in latest.values() if x["correct"] is False][:limit]
