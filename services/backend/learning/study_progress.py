"""Read-only evidence for the next study step. No scores or inferred traits."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import and_, case, func, or_, select

from .agent_schema import conversations, readable_payload, runs
from .assessment_scope import assessments
from .classroom_schema import courses, lessons, recordings, terms
from .db import Asset
from .desktop_schema import note_revisions, term_settings
from .exam_schema import exams
from .workspace_schema import activities, notes

DAY = 86400
LIMIT = 160
LABELS = {"guess": "这次是蒙的", "hint": "看过提示", "disputed": "题目存疑"}


def restricted(db, owner, now):
    return bool(db.scalar(select(assessments.c.owner).where(assessments.c.owner == owner,
        or_(assessments.c.ends_at.is_(None), assessments.c.ends_at > now))) or
        db.scalar(select(exams.c.id).where(exams.c.owner == owner, exams.c.state == "active",
                                         exams.c.ends_at > now).limit(1)))


def course_map(db, owner, now, timezone):
    today = datetime.fromtimestamp(now, ZoneInfo(timezone)).date()
    rows = db.execute(select(courses.c.id, courses.c.name, terms.c.name.label("term"),
        term_settings.c.starts_on, term_settings.c.teaching_weeks).select_from(
            courses.join(terms, terms.c.id == courses.c.term_id)
            .outerjoin(term_settings, term_settings.c.term_id == terms.c.id)
        ).where(courses.c.owner == owner, terms.c.owner == owner)).mappings()
    return {r.id: dict(course=r.name, term=r.term, current=not r.starts_on or
        r.starts_on <= today < r.starts_on + timedelta(weeks=r.teaching_weeks)) for r in rows}


def authorized(db, owner, sources, catalog):
    """Validate live links in batches. Never carry excerpts into a progress list."""
    def keys(name):
        return {s[name] for s in sources if s.get(name)}

    files = keys("asset_id") | keys("attachment_id")
    links = db.execute(select(Asset.id, Asset.course_id, Asset.name).where(Asset.owner == owner,
        Asset.id.in_(files), ~Asset.internal_snapshot)).all() if files else []
    file_map = {r.id: r.course_id for r in links}
    names = {r.id: r.name for r in links}
    note_ids = keys("note_id")
    note_map, changed = {}, set()
    if note_ids:
        note_map = dict(db.execute(select(notes.c.id, notes.c.source["course_id"].as_string()).where(
            notes.c.id.in_(note_ids), notes.c.owner == owner)).all())
        changed = set(db.execute(select(note_revisions.c.note_id, note_revisions.c.revision).where(
            note_revisions.c.owner == owner, note_revisions.c.note_id.in_(note_ids))))
    rec_ids = keys("recording_id")
    rec_map = dict(db.execute(select(recordings.c.id, lessons.c.course_id).join(
        lessons, lessons.c.id == recordings.c.lesson_id).where(recordings.c.id.in_(rec_ids),
        recordings.c.owner == owner, lessons.c.owner == owner, ~lessons.c.cancelled)).all()) if rec_ids else {}

    for ref in sources:
        course = ref.get("course_id")
        valid = not (ref.get("changed") or ref.get("unavailable"))
        for field, index in (("asset_id", file_map), ("attachment_id", file_map),
                             ("note_id", note_map), ("recording_id", rec_map)):
            key = ref.get(field)
            if not key:
                continue
            if key not in index or (course and index[key] and index[key] != course):
                valid = False
            course = course or index.get(key)
        if (ref.get("note_id"), ref.get("note_revision")) in changed:
            valid = False
        origin = None
        if asset_id := ref.get("asset_id"):
            origin = names.get(asset_id)
            if origin and ref.get("page"):
                origin = f"{origin} · 第 {ref['page']} 页"
        elif ref.get("recording_id"):
            origin = "课堂录音"
        elif ref.get("note_id"):
            origin = "课程笔记"
        yield valid and (not course or course in catalog), course, origin


def family(row, course_id):
    # An explicitly requested variant or the exact same graph edge is a link.
    # Sharing a course, page or keyword does not make two answers comparable.
    if row.graph and row.edge is not None:
        return (course_id, row.graph, row.edge)
    if row.question and course_id:
        from .learning_skills import describe
        operation = describe(row.question)
        if operation["skill_id"] != "unknown":
            return (course_id, operation["family"])
    return (course_id, row.variant_of or row.id)


def progress(db, owner, now, catalog, *, course=None, scope=None, graphs=None):
    """Return only small fact records. Never fetch explanations, keys or draft text."""
    from .attempt_evidence import interpretation, latest_feedback, personal_history, quiz_assistance, visible_sources
    from .evidence_schema import changes
    if not personal_history(db, owner):
        return dict(history=[], drafts=[], cards=[], latest=[], limited=False)
    a = activities.c
    origin = runs.join(conversations, and_(conversations.c.id == runs.c.conversation_id,
                                           conversations.c.owner == owner))
    visible = select(runs.c.id).select_from(origin).where(runs.c.id == a.origin_run,
        runs.c.owner == owner, runs.c.state == "completed", ~conversations.c.archived,
        readable_payload()["assessment_rule"].as_string().is_(None)).exists()
    # Limit *before* reading individual JSON keys. With a small or recently
    # populated tenant the planner can prefer the owner-only index plus a sort.
    # Projecting the JSON on that scan made time proportional to the whole term.
    recent = select(activities).where(a.owner == owner, a.kind.in_(("quiz", "flashcards")),
        a.touched_at.between((now - 30 * DAY) * 1000, now * 1000 + 999),
        or_(a.origin_run.is_(None), visible))
    if graphs is not None:
        recent = recent.where(a.source["activity_id"].as_string().in_(graphs))
    if course:
        linked = a.source["course_id"].as_string()
        recent = recent.where(or_(linked == str(course), linked.is_(None)))
    for k in ("note_id", "asset_id", "recording_id"):
        if (scope or {}).get(k):
            recent = recent.where(a.source[k].as_string() == str(scope[k]))
    a = recent.order_by(a.touched_at.desc(), a.id.desc()).limit(LIMIT + 1).subquery("recent").c
    cols = ("asset_id", "attachment_id", "note_id", "note_revision", "recording_id", "course_id",
            "lesson_id", "file_revision", "page", "segment", "changed", "unavailable")
    query = select(a.id, a.kind, a.answered_at, a.touched_at, a.reflection, a.variant_of, a.origin_run,
        *[a.source[k].label(k) for k in cols], a.source["activity_id"].label("graph"),
        a.source["edge_index"].label("edge"), a.answer["correct"].label("correct"),
        a.product["question"].label("question"), a.product["version"].label("version"),
        a.answer["version"].label("answered_version"),
        a.answer["assistance"].label("assistance"), a.answer["assistance_timing"].label("timing"),
        a.answer["help_count"].label("help_count"),
        a.answer["choice"].label("choice"), a.answer["remembered"].label("remembered"),
        case((a.kind == "flashcards", func.json_array_length(a.product["cards"]))).label("card_count"),
        a.draft["choice"].label("draft_choice"), a.draft["revision"].label("revision"),
        a.draft["skipped"].label("skipped"),
        (func.length(func.btrim(a.draft["reason"].as_string())) > 0).label("written")
    ).order_by(a.touched_at.desc(), a.id.desc())
    rows = db.execute(query).mappings().all()
    refs = [{k: r[k] for k in cols if r[k] is not None} for r in rows[:LIMIT]]
    history, drafts, cards, last, pending = [], [], [], {}, {}
    edited = {row.evidence_id: row for row in db.execute(select(changes).where(changes.c.owner == owner,
        changes.c.evidence_id.in_(["quiz:" + r.id for r in rows])))} if rows else {}
    for row, source in zip(rows, visible_sources(db, owner, refs, activity_summary=True) if refs else ()):
        if not source:
            continue
        cid, origin = source["course_id"], source["location"]
        if (cid and cid not in catalog) or (course and cid != course):
            continue
        item = dict(id=row.id, course_id=cid, touched=row.touched_at, origin=row.origin_run, location=origin)
        if row.kind == "flashcards":
            if row.remembered and row.card_count:
                remembered = [row.remembered.get(str(i)) for i in range(row.card_count)]
                cards.append(dict(**item, total=row.card_count, again=remembered.count(False),
                                  left=remembered.count(None), known=remembered.count(True)))
        elif row.answered_at and row.choice is not None and type(row.correct) is bool:
            if row.answered_version is not None and row.answered_version != (row.version or 1):
                continue
            key = family(row, cid)
            edit = edited.get("quiz:" + row.id)
            assistance, timing = quiz_assistance(row.assistance, row.timing, row.help_count)
            state = interpretation(row.correct, assistance, timing, latest_feedback(row.reflection, edit))
            if state == "withdrawn":
                continue
            flag = {"assisted":"hint", "guess":"guess", "disputed":"disputed"}.get(state, "clear")
            fact = dict(**item, at=row.answered_at, correct=row.correct, group=key, state=state,
                        flag=flag, revision=(row.reflection or {}).get("revision", 0) + (edit.revision if edit else 0))
            history.append(fact)
            other = last.get(key)
            if not other or fact["at"] > other["at"]:
                last[key] = fact
        elif not row.answered_at and (row.skipped or row.draft_choice is not None or row.written):
            key = family(row, cid)
            pending.setdefault(key, row.touched_at)
            if not row.skipped:
                drafts.append(dict(**item, revision=row.revision, written=bool(row.written),
                                   selected=row.draft_choice is not None))
    for key, fact in last.items():
        fact["pending"] = pending.get(key, 0) >= fact["at"]
    return dict(history=sorted(history, key=lambda f: f["at"], reverse=True), drafts=drafts,
                cards=cards, latest=list(last.values()), limited=len(rows) > LIMIT)


def enrich_week(db, owner, facts, now, course=None, scope=None):
    """Count only what was tested. Do not fetch raw answers in study-now."""
    from .attempt_evidence import access, project
    if not access(db, owner):
        return
    rows = project(db, owner, at_ms=now*1000+999, since=(now-7*DAY)*1000,
                   kinds=("mastery", "probe", "experiment"))
    facts["other_checks"] = [dict(kind=r["kind"], state=r["state"], correct=r["correct"])
        for r in rows if (not course or course == r["course_id"]) and all(
            not (scope or {}).get(k) or str(scope[k]) == r["source"].get(k)
            for k in ("asset_id", "note_id", "recording_id"))]


def weekly(facts, now, catalog):
    """Conservative history. A correct variant can retire a suggestion, never prove mastery."""
    first = (now - 7 * DAY) * 1000
    rows = [x for x in facts["history"] if x["at"] >= first]
    attempts = [x for x in rows if x["flag"] != "disputed"]
    disputed = len(rows) - len(attempts)
    groups = {x["group"] for x in attempts if not x["correct"]}
    changed = sum(x["group"] in groups and x["correct"] and x["flag"] == "clear"
                  for x in facts["latest"])
    draft_count = sum(x["touched"] >= first for x in facts["drafts"])
    cards = [x for x in facts["cards"] if x["touched"] >= first]
    course_ids = list(dict.fromkeys(x["course_id"] for x in rows if x["course_id"]))
    lines = []
    if attempts:
        lines.append(f"交过 {len(attempts)} 道选择题，选对 {sum(x['correct'] for x in attempts)} 道。")
        for flag, word in (("guess", "蒙的"), ("hint", "看过提示")):
            n = sum(x["flag"] == flag for x in attempts)
            if n:
                lines.append(f"其中 {n} 道你标过“{word}”。")
        if changed:
            lines.append(f"有 {changed} 组题你先选错，后来做关联题时选对了，暂时不再推这组。")
    if disputed:
        lines.append(f"另有 {disputed} 道题你标了存疑，已从上面的统计和复练中排除。" if attempts else
                     f"{disputed} 道题你标了存疑，已从统计和复练中排除。")
    if draft_count:
        lines.append(f"还有 {draft_count} 份未提交的草稿。")
    if cards:
        lines.append(f"复习过 {len(cards)} 组记忆卡，目前有 {sum(c['again'] for c in cards)} 张标了再看。")
    other = facts.get("other_checks", [])
    for kind, label in (("mastery", "专项作答"), ("probe", "换题核对"), ("experiment", "实践子技能")):
        eligible = [r for r in other if r["kind"] == kind and r["state"] != "disputed"]
        if eligible:
            known = sum(r["state"] == "independent" and r["correct"] for r in eligible)
            partial = sum(r["state"] == "partial" for r in eligible)
            lines.append(f"{label}核对 {len(eligible)} 次，独立答对 {known} 次，部分正确 {partial} 次。")
    if not lines:
        return "近 7 天没有找到可核对的作答、草稿或记忆卡进度。看过课件或打开题目都不会自动记成练习。"
    scope = "近 7 天" + ("，只统计最近 160 次活动" if facts["limited"] else "")
    if course_ids:
        names = [catalog[cid]["course"] for cid in course_ids[:3]]
        scope += " · " + "、".join(names) + ("等" if len(course_ids) > 3 else "")
    return scope + "\n\n" + "\n\n".join(lines)


def planning_context(db, run, course, now):
    """Small, structured, course-only input for open-ended planning in chat."""
    from .advice_policy import settings
    if not course or run["payload"].get("assessment_rule") or restricted(db, run["owner"], now):
        return None
    owner = run["owner"]
    prefs = settings(db, owner)
    catalog = course_map(db, owner, now, prefs.timezone)
    if course not in catalog:
        return None
    scope = dict(run["payload"].get("source") or {})
    if note := run["payload"].get("note_id"):
        scope["note_id"] = note
    facts = progress(db, owner, now, catalog, course=course, scope=scope)
    enrich_week(db, owner, facts, now, course, scope)
    if not (facts["history"] or facts["drafts"] or facts["cards"] or facts.get("other_checks")):
        return None
    return weekly(facts, now, catalog)
