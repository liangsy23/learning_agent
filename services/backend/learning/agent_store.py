"""Execution storage; account checks and commits do not depend on a browser."""
import hashlib
import json
import time
from uuid import NAMESPACE_URL, uuid4, uuid5

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from .agent_schema import ACTIVE_STATES, commands, conversations, course_scope, events, messages, native_sessions, runs
from .db import Binding, sessions
from .agent_native import public_products, verified_grade_event
from .reply_style import clean_scroll_headline
from .workspace_schema import study_generations
from . import practice
from . import workspace_context


def now_ms():
    return time.time_ns() // 1_000_000


def owned_conversation(db, owner, key, lock=False):
    query = select(conversations).where(conversations.c.id == str(key), conversations.c.owner == owner)
    row = db.execute(query.with_for_update() if lock else query).mappings().first()
    if not row:
        raise HTTPException(404, "对话不存在")
    return row


def owned_run(db, owner, key, lock=False):
    query = select(runs).where(runs.c.id == str(key), runs.c.owner == owner)
    row = db.execute(query.with_for_update() if lock else query).mappings().first()
    if not row:
        raise HTTPException(404, "任务不存在")
    return row


def run_view(row, db=None):
    view = {k: row[k] for k in ("id", "conversation_id", "engine", "capability", "state", "created", "updated", "answer", "waiting", "error")}
    if row.get("payload", {}).get("practice"):
        view["waiting"] = None
        if row.state != "completed":
            view["answer"] = ""
    if row.get("payload", {}).get("review_dependency") and row["state"] == "completed":
        from .teaching_api import active, CHANGED
        if db is None or not active(db, row):
            view.update(answer=CHANGED, waiting=None)
    from .reply_style import public_error,visible_prose
    view["answer"] = clean_scroll_headline(visible_prose(view["answer"]))
    view["error"] = public_error(view["error"])
    if row.get("payload", {}).get("background_research"):
        view["background_research"] = True
        if db is not None:
            from .research_policy import visible_progress
            view["research_progress"] = visible_progress(db, row)
    if row.get("payload", {}).get("navigation"):
        view["may_open"] = True
        if db is not None and row["state"] == "completed":
            if action := workspace_context.pending_action(db,row):
                view["workspace_action"] = action
    return view


def conversation_view(db, owner, key, limit=None, before=None, at=None):
    row = owned_conversation(db, owner, key)
    query = select(messages).where(messages.c.conversation_id == row.id)
    if before is not None:
        query = query.where(messages.c.ordinal < before)
    if at is not None:
        query = query.where(messages.c.ordinal >= at)
    if limit is None:
        items = list(db.execute(query.order_by(messages.c.ordinal)).mappings())
        older = False
    else:
        order = messages.c.ordinal if at is not None else messages.c.ordinal.desc()
        page = list(db.execute(query.order_by(order).limit(limit + 1)).mappings())
        older = len(page) > limit if at is None else bool(db.scalar(select(messages.c.id).where(
            messages.c.conversation_id == row.id, messages.c.ordinal < at).limit(1)))
        items = sorted(page[:limit], key=lambda message: message.ordinal)
    working = db.execute(select(runs).where(runs.c.conversation_id == row.id,
        runs.c.state.in_(ACTIVE_STATES))).mappings().all()
    active = next((r for r in working if not r.payload.get("background_research")), None)
    research = next((r for r in working if r.payload.get("background_research")), None)
    projected = []
    submissions = {}
    hidden = None
    from .study import by_ids
    activity_ids = {k for m in items for k in m.data.get("activity_ids", [])}
    activity_ids.update(m.data["study_receipt"] for m in items if m.data.get("study_receipt"))
    activity_ids.update(m.data["study_source"]["activity_id"] for m in items
                        if m.data.get("guide_recall_ref") and (m.data.get("study_source") or {}).get("activity_id"))
    linked = {m.data["study_now"]["target"] for m in items if (m.data.get("study_now") or {}).get("target")}
    submitted = set()
    if linked:
        from .workspace_schema import activities
        submitted = set(db.scalars(select(activities.c.id).where(activities.c.owner == owner,
            activities.c.id.in_(linked), activities.c.kind == "quiz", activities.c.answered_at.is_not(None))))
    from .study_execution import projected as load_guides, with_state
    checkpoints, citations = load_guides(db, owner, items)
    from .study_pages import projections
    page_cards = projections(db, owner, items, now_ms() // 1000)
    # Deleting a course cascades to its lookup jobs. An old conversation
    # must not keep refreshing forever after the job has disappeared.
    waiting = {m.run_id for m in items if m.data.get("page_wait")}
    if waiting:
        from .library_schema import waits
        waiting.difference_update(db.scalars(select(waits.c.run_id).where(waits.c.run_id.in_(waiting))))
    study_items = by_ids(db, owner, activity_ids)
    pending = {m.id: m.data["material_pending"] for m in items if m.data.get("material_pending")}
    choices = {}
    if pending:
        from .study_material import options
        choices = dict(zip(pending, options(db, owner, pending.values())))
    reminder_ids = {r["goal_id"] for m in items for r in m.data.get("receipts", [])
                    if r.get("kind") == "reminder" and r.get("goal_id")}
    reminders = {}
    if reminder_ids:
        from .advice_api import reminder_views
        reminders = reminder_views(db, owner, reminder_ids)
    additions={s["addition_id"] for m in items if (s:=m.data.get("semester")) and s.get("addition_id")}
    if additions:
        from .note_additions import applied_ids
        additions -= applied_ids(db,owner,additions)
    exam_ids = {m.data["exam"]["id"] for m in items if (m.data.get("exam") or {}).get("id")}
    exam_states = {}
    if exam_ids:
        from .exam_schema import exams
        stamp = now_ms() // 1000
        exam_states = {s.id: {"state": "expired" if s.state == "active" and s.ends_at <= stamp else s.state,
                              "ends_at": s.ends_at, "server_now": stamp}
                       for s in db.execute(select(exams.c.id, exams.c.state, exams.c.ends_at)
                           .where(exams.c.owner == owner, exams.c.id.in_(exam_ids)))}
    for message in items:
        value = {k: message[k] for k in ("id", "role", "text", "data", "created", "run_id", "ordinal")}
        if message.data.get("guide_recall_ref"):
            value["data"] = dict(message.data)
            value["data"].pop("guide_recall_ref")
            place = value["data"]["study_source"]
            graph = study_items.get(place.get("activity_id"))
            page = page_cards[message.id][0]
            index = place.get("edge_index")
            if (not row.archived and graph and graph["kind"] == "graph" and not page.get("unavailable")
                    and all(page[k] == place.get(k) == graph["source"].get(k) for k in ("course_id", "asset_id", "page"))
                    and type(index) is int and 0 <= index < len(graph["product"]["edges"])):
                edge = graph["product"]["edges"][index]
                value["data"]["guide_recall"] = {k: edge[k] for k in ("start", "relation", "end")}
            else:
                value["data"].pop("guide_retry", None)
                value["data"]["study_source"] = {"unavailable": True}
                value["text"] = "这次没能出题，当前无法核对原页。"
        elif message.id in page_cards:
            field = "study_pages" if message.data.get("study_pages") else "reference_pages"
            value["data"] = {**value["data"], field: page_cards[message.id]}
        if message.data.get("semester"):
            from .semester import public
            value["data"]={**value["data"],"semester":public(message.data["semester"])}
        if message.run_id in waiting and message.data.get("page_wait"):
            value["data"] = {k: v for k, v in message.data.items() if k != "page_wait"}
            value["text"] = "这次原页查找已结束。可以在当前课程资料里重新查找。"
        if value["data"].get("files"):
            from .agent_files import hidden_snapshot_ids, visible_files
            if hidden is None:
                hidden = hidden_snapshot_ids(db, owner)
            value["data"] = visible_files(value["data"], hidden)
        if value["role"] == "assistant":
            from .reply_style import visible_prose
            value["text"] = clean_scroll_headline(visible_prose(value["text"]))
            if suggestion := value["data"].get("study_now"):
                link = dict(suggestion)
                target = link.pop("target", None)
                if target:
                    link["anchor"] = message.run_id
                    if target in submitted:
                        link["action"] = "回看原答"
                        value["text"] = "这道题已经提交，可以回看原答和当时的思路。"
                value["data"] = {**value["data"], "study_now": link}
            if upload := value["data"].get("guide_material"):
                if upload["expires"] <= now_ms() // 1000 or row.archived:
                    value["data"] = dict(value["data"])
                    value["data"].pop("guide_material")
                    value["text"] = "这次复习未开始，原来的上传入口已关闭。"
            if message.id in choices:
                value["data"] = dict(value["data"])
                value["data"].pop("material_pending")
                value["data"]["study_materials"] = choices[message.id]
                if not choices[message.id] and pending[message.id]["files"]:
                    value["text"] = "原来的候选资料已更改。附上文件并回复“用这份”就能继续。"
                elif choices[message.id]:
                    # A text-only client can still pick an ordinal. Keep the
                    # labels out of the stored history and stale device state.
                    value["data"]["material_prompt"] = value["text"]
                    value["text"] += "\n\n" + "\n".join(
                        f"{m['index']}. " + " · ".join(filter(None, (m["name"], m["course"], m["term"])))
                        for m in choices[message.id])
                    value["text"] += f"\n\n例如“用第 {choices[message.id][0]['index']} 份”。"
            if value["data"].get("receipts") and reminder_ids:
                ids = dict.fromkeys(r["goal_id"] for r in value["data"]["receipts"] if r.get("kind") == "reminder")
                if ids:
                    value["data"] = {**value["data"], "reminders": [
                        reminders.get(k, {"goal_id": k, "delivery": "removed"}) for k in ids]}
            if receipt := value["data"].get("study_receipt"):
                original = study_items.get(receipt)
                if original and original["kind"] == "quiz" and original["answer"]:
                    # Asking what one chose needn't reveal the correct option.
                    prompt = {key: original["product"][key] for key in ("question", "options")}
                    from .practice import location
                    place = location(original["source"])
                    for flag in ("changed", "unavailable"):
                        if original["source"].get(flag):
                            place[flag] = True
                    value["data"] = {**value["data"], "study_prompt": prompt, "study_source": place}
                else:
                    value["data"] = {**value["data"], "study_source": {"unavailable": True}}
            if guide := value["data"].get("study_guide"):
                current = with_state(guide, checkpoints.get(guide["root"]), now_ms() // 1000, citations)
                value["data"] = {**value["data"], "study_guide": current}
            if value["data"].get("activity_ids"):
                cards = [study_items[k] for k in message.data["activity_ids"] if k in study_items]
                value["data"] = {**value["data"], "activities": cards}
        if value["role"] == "user" and value["run_id"] and value["data"].get("mastery_answer"):
            submissions[value["run_id"]] = value["data"]["mastery_answer"]
        if (value["data"].get("semester") or {}).get("addition_id") in additions:
            value["data"]={**value["data"],"semester":{"state":"undone"}}
            value["text"]="这次整理已撤销，或原笔记已移除。"
        if exam_id := (value["data"].get("exam") or {}).get("id"):
            live = exam_states.get(exam_id, {"state": "unavailable"})
            value["data"] = {**value["data"], "exam": {**value["data"]["exam"], **live}}
            value["text"] = {
                "active": "考试还在计时，回到试卷就能接着写。",
                "expired": "作答时间已到。可以打开试卷，按限时内保存的答案批改。",
                "submitted": "已交卷，等待批改。",
                "graded": "试卷已批改，可以逐题回看。",
                "replaced": "这份试卷已按后来的要求更新。",
                "unavailable": "",
            }.get(live["state"], value["text"])
        if value["data"].get("products"):
            value["data"] = {**value["data"], "products": public_products(
                [{"metadata": p} for p in value["data"]["products"]], submissions.get(value["run_id"]))}
        if value["data"].get("transfer_reviewed"):
            from .teaching_api import message_view
            value["data"], value["text"] = message_view(db, owner, message.run_id, value["data"], value["text"])
        projected.append(value)
    from .experiment_api import add_to_messages
    workspace_context.project(db, owner, projected)
    from .study_comparison import project as project_comparisons
    project_comparisons(db, owner, projected)
    from .classroom_changes import project as project_lessons
    project_lessons(db,owner,projected)
    from .chat_navigation import project as followup_actions
    followup_actions(db,owner,projected)
    add_to_messages(db, owner, projected)
    from .chat_retry import project as project_failures
    projected = project_failures(db, owner, row.id, projected)
    from .terra import enabled as supports_high
    return dict(row) | {"messages": projected, "supports_high":supports_high(owner),
                        "active_run": run_view(active) if active else None,
                        "research_run": run_view(research, db) if research else None,
                        "before": items[0].ordinal if older and items else None}


def create_conversation(db, owner, key, title):
    old = db.execute(select(conversations).where(conversations.c.id == str(key))).mappings().first()
    if old:
        return owned_conversation(db, owner, key)
    stamp = now_ms()
    db.execute(insert(conversations).values(id=str(key), owner=owner, title=title, created=stamp, updated=stamp, archived=False).on_conflict_do_nothing())
    return owned_conversation(db, owner, key)


def add_event(db, key, kind, data, native_seq=None):
    query = insert(events).values(run_id=key, kind=kind, data=data, created=now_ms(), native_seq=native_seq)
    if native_seq is not None:
        query = query.on_conflict_do_nothing(index_elements=[events.c.run_id, events.c.native_seq])
    return db.scalar(query.returning(events.c.id))


def append_message(db, conversation, key, role, text, data=None, run=None, native_ref=None, native_message=None):
    query = insert(messages).values(id=str(key), conversation_id=conversation, run_id=run, role=role, text=text,
        data=data or {}, created=now_ms(), native_ref=native_ref, native_message=native_message).on_conflict_do_nothing()
    return db.scalar(query.returning(messages.c.id))


def fingerprint_for(conversation, data):
    return hashlib.sha256(json.dumps([str(conversation), data], ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def enqueue(db, owner, conversation, key, text, engine, capability, payload, fingerprint=None, *, retry_message=None):
    item = owned_conversation(db, owner, conversation, lock=True)
    if item.archived:
        raise HTTPException(409, "请先恢复这段对话")
    binding = db.get(Binding, owner)
    if not binding:
        raise HTTPException(503, "当前账号尚未绑定阿蓝")
    fingerprint = fingerprint or fingerprint_for(conversation, [text, engine, capability, payload])
    prior = db.execute(select(runs).where(runs.c.id == str(key))).mappings().first()
    if prior:
        prior = owned_run(db, owner, key)
        if prior.fingerprint != fingerprint:
            raise HTTPException(409, "该提交标识已用于另一条请求")
        return prior, False
    # The conversation row is locked above. Only explicitly confirmed
    # background research may overlap a chat on a different native session.
    for other in db.execute(select(runs.c.engine, runs.c.capability, runs.c.payload).where(
            runs.c.conversation_id == str(conversation), runs.c.state.in_(ACTIVE_STATES))):
        parallel = (
            (other.payload.get("background_research") and engine == "qwenpaw" and capability == "chat")
            or (payload.get("background_research") and other.engine == "qwenpaw" and other.capability == "chat")
        )
        if other.engine == engine or not parallel:
            raise HTTPException(409, "这段对话还有正在处理的事项，请继续或结束后再发送")
    origin = getattr(binding, engine)
    scope = str(course_scope(payload))
    ref = db.execute(select(native_sessions).where(native_sessions.c.conversation_id == str(conversation),
        native_sessions.c.engine == engine, native_sessions.c.origin == origin,
        native_sessions.c.course_scope == scope)).mappings().first()
    if not ref:
        ref_key = str(uuid4())
        # QwenPaw accepts a caller-supplied identity. DeepTutor assigns its own
        # on first admission, then the worker records it on this exact ref.
        native_key = uuid5(NAMESPACE_URL, f"alan:{conversation}:course:{scope}") if scope else conversation
        db.execute(native_sessions.insert().values(id=ref_key, conversation_id=str(conversation), engine=engine, origin=origin,
            course_scope=scope,session_id="alan-" + str(native_key) if engine == "qwenpaw" else None, chat_id=None,
            user_id=owner if engine == "qwenpaw" else "local", agent_id="default", synced_order=0))
    else:
        ref_key = ref.id
    stamp = now_ms()
    db.execute(runs.insert().values(id=str(key), owner=owner, conversation_id=str(conversation), engine=engine,
        capability=capability, text=text, payload=payload, fingerprint=fingerprint, state="queued", created=stamp, updated=stamp,
        native_ref=ref_key, native_turn=None, native_seq=0, dispatched=False, attempts=0, answer="", waiting=None, error="",
        cancel_requested=False, lease=None, lease_until=0))
    if payload.get("practice"):
        db.execute(study_generations.insert().values(run_id=str(key), origin=origin))
    context = {k: payload[k] for k in ("source", "note_id", "knowledge_ids", "knowledge_titles", "research_scope",
                                      *workspace_context.TURN_FIELDS) if payload.get(k)}
    user_data = {"context": context} if context else {}
    if payload.get("attachments"):
        user_data["files"] = payload["attachments"]
    for name in ("mastery_answer", "mastery_skip"):
        if payload.get(name):
            user_data[name] = payload[name]
    if retry_message is None:
        append_message(db, str(conversation), uuid5(NAMESPACE_URL, str(key) + ":user"), "user",
                       payload.get("study_choice_text", text), user_data, run=str(key))
    else:
        # Keep the question's identity, creation time, position and links. The
        # earlier attempt and its event history remain in the execution log.
        changed = db.execute(update(messages).where(
            messages.c.conversation_id == str(conversation), messages.c.role == "user",
            messages.c.id == retry_message.id, messages.c.run_id == retry_message.run_id
        ).values(run_id=str(key), data=user_data)).rowcount
        if changed != 1:
            raise HTTPException(409, "这条问题已经更新，请刷新对话。")
    add_event(db, str(key), "queued", {})
    changed = {"updated": stamp}
    if item.title == "新对话":
        changed["title"] = " ".join(text.split())[:48]
    db.execute(update(conversations).where(conversations.c.id == str(conversation)).values(**changed))
    return owned_run(db, owner, key), True


class LeaseLost(RuntimeError):
    pass


def claim():
    stamp = now_ms()
    with sessions.begin() as db:
        pending = select(commands.c.run_id).where(commands.c.state == "pending")
        row = db.execute(select(runs).where(runs.c.lease_until < stamp,
            (runs.c.state.in_(("queued", "running", "recovering", "cancelling"))) |
            ((runs.c.state == "waiting_input") & runs.c.id.in_(pending)))
            .order_by(runs.c.created).with_for_update(skip_locked=True).limit(1)).mappings().first()
        if not row:
            return None
        lease = str(uuid4())
        db.execute(update(runs).where(runs.c.id == row.id).values(lease=lease, lease_until=stamp + 60_000,
            state="recovering" if row.dispatched else "running", attempts=row.attempts + 1, updated=stamp))
        return row.id, lease


def load_execution(key, lease):
    with sessions.begin() as db:
        row = db.execute(select(runs).where(runs.c.id == key, runs.c.lease == lease)).mappings().first()
        if not row:
            raise LeaseLost()
        ref = db.execute(select(native_sessions).where(native_sessions.c.id == row.native_ref)).mappings().one()
        return dict(row), dict(ref)


def persist(key, lease_token, kind=None, data=None, native_seq=None, *, attachment_labels=None, attachment_coverage=None, **values):
    with sessions.begin() as db:
        row = db.execute(select(runs).where(runs.c.id == key, runs.c.lease == lease_token).with_for_update()).mappings().first()
        if not row:
            raise LeaseLost()
        if attachment_labels:
            original = db.execute(select(messages.c.id, messages.c.data).where(
                messages.c.run_id == key, messages.c.conversation_id == row.conversation_id,
                messages.c.role == "user").order_by(messages.c.ordinal).limit(1)).first()
            if original and original.data.get("files"):
                coverage=attachment_coverage or {}
                files = [{**file, "preparation": attachment_labels.get(file["id"], "未取得可读内容"),
                          **({"coverage":coverage[file["id"]]} if file["id"] in coverage else {})}
                         for file in original.data["files"]]
                db.execute(update(messages).where(messages.c.id == original.id)
                           .values(data={**original.data, "files": files}))
        if kind == "tool" and data and (row.payload.get("guide_request") or data.get("name") in (
                "learning_course_materials", "learning_practice_history", "learning_study_step")):
            # Tool content belongs to the authenticated native workspace, not
            # the chat event log. The UI needs only the name and current state.
            data = {k: data[k] for k in ("name", "state") if k in data}
        if row.payload.get("check_transfer"):
            # Never persist native prose, tool results or follow-up questions before review.
            values.pop("answer", None)
            values.pop("waiting", None)
            if kind == "status":
                data = {"phase": (data or {}).get("phase", "running")}
            elif kind == "tool":
                data = {k:v for k,v in (data or {}).items() if k in ("name", "state")}
            else:
                kind, data = None, None
        if row.payload.get("practice"):
            if kind == "study_candidate":
                # A late, conflicting candidate invalidates the card without
                # moving the transport cursor backwards.
                practice.stage(db, row, data)
                kind, data = "status", {"phase": "checking_questions"}
            elif kind not in (None, "status"):
                return
            values.pop("answer", None)
            values.pop("waiting", None)
        if native_seq is not None and native_seq <= row.native_seq:
            return
        if kind:
            event_data = verified_grade_event(data, row.payload.get("mastery_answer")) if kind in ("product", "tool", "result") else data
            add_event(db, key, kind, event_data or {}, native_seq)
        if kind == "waiting" and data.get("text"):
            identity = str(native_seq) if native_seq is not None else hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
            append_message(db, row.conversation_id, uuid5(NAMESPACE_URL, key + ":question:" + identity), "assistant", data["text"],
                {"kind": "question", "questions": data.get("questions", [])}, run=key)
        if native_seq is not None:
            values["native_seq"] = native_seq
        changes = {"updated": now_ms(), "lease_until": now_ms() + 60_000, **values}
        db.execute(update(runs).where(runs.c.id == key, runs.c.lease == lease_token).values(**changes))


def finish(key, lease, state, answer="", error="", *, local_action=False, retry_skill=False, guided=None, exam=None, exam_paper=None, located=None, comparison=None, semester=None, clip=None, lesson_change=None):
    with sessions.begin() as db:
        row = db.execute(select(runs).where(runs.c.id == key, runs.c.lease == lease).with_for_update()).mappings().first()
        if not row:
            raise LeaseLost()
        from .reply_style import public_error,visible_prose
        error = public_error(error)
        answer = visible_prose(answer)
        if state in ("failed","interrupted"):
            original=db.execute(select(messages.c.id,messages.c.data).where(
                messages.c.run_id==key,messages.c.role=="user").order_by(messages.c.ordinal).limit(1)).first()
            if original:
                db.execute(update(messages).where(messages.c.id==original.id).values(
                    data={**original.data,"can_restore":True}))
        private_quiz = bool(row.payload.get("practice"))
        skill = row.payload.get("study_skill")
        if (row.payload.get("check_transfer") or private_quiz or skill or row.payload.get("study_action")
                or row.payload.get("material_pending") or row.payload.get("guide_request")) and row.cancel_requested:
            state, answer, error = "cancelled", "", ""
        outputs = db.execute(select(events).where(events.c.run_id == key, events.c.kind.in_(("result", "product", "tool", "files"))).order_by(events.c.id)).mappings().all()
        products = public_products([{"data": event.data} for event in outputs], row.payload.get("mastery_answer"))
        data = {"engine": row.engine, "capability": row.capability}
        if state == "completed" and not row.cancel_requested and row.payload.get("line_plot") and answer:
            data["line_plot"] = row.payload["line_plot"]
        if exam and state == "completed":
            if row.cancel_requested:
                state, answer = "cancelled", ""
            else:
                from .exam_dialogue import publish as publish_exam
                if exam_paper and not publish_exam(db, row.owner, exam, exam_paper):
                    answer = "原试卷刚刚开始或已有新版本，已保留现有试卷，没有另开考试。"
                else:
                    data["exam"] = exam
        if state=="completed" and not row.payload.get("navigation") and not row.payload.get("assessment_rule"):
            if row.payload.get("preferences"):
                data["preferences"] = row.payload["preferences"]
        if row.payload.get("review_dependency") and state == "completed":
            from . import teaching_api
            from .advice_policy import lock_owner
            lock_owner(db, row.owner)
            prior = teaching_api.authorized_review(db, row)
            if not prior:
                state, answer, error = "failed", "", teaching_api.CHANGED
            elif prior.get("teaching"):
                if not answer or not teaching_api.save(db, row, prior, now_ms()):
                    state, answer, error = "failed", "", "核对条件有变，请回到原题重新提问。"
                else:
                    data["teaching_ref"] = key
        if (row.dispatched and row.payload.get("reference_pages") and not row.cancel_requested
                and not row.payload.get("check_transfer")):
            # Keep successful local work available if the subsequent model
            # request fails. Never replay the turn, or mark it as completed.
            if state == "completed" and answer:
                data["reference_pages"] = row.payload["reference_pages"]
            elif state == "failed":
                if not answer:
                    answer = "这次回答没能完成。可以先看查到的原页，也可以从下面选一种方式接着学。"
                data.update(reference_pages=row.payload["reference_pages"], page_fallback=True)
        if (row.payload.get("study_need") == "worked" and state == "completed"
                and answer == row.payload.get("material_clarification")):
            data["study_need"] = "worked"
        if (row.payload.get("material_pending") and state == "completed"
                and answer == row.payload.get("material_clarification")):
            data["material_pending"] = row.payload["material_pending"]
        if (row.payload.get("guide_request") and state == "completed"
                and row.payload.get("teaching_stage") != "probe"):
            from .study_execution import commit_step
            answer, fields = commit_step(db, row, answer, guided, now_ms())
            data.update(fields)
        if lesson_change and state=="completed":
            if row.cancel_requested:
                state,answer="cancelled",""
            else:
                from .classroom_changes import apply
                answer,data["lesson_change"]=apply(db,row.owner,row.text,lesson_change)
        if semester and state=="completed":
            from .semester import public
            data["semester"]=semester if semester.get("state")=="clarify" else public(semester)
        if row.payload.get("classroom_question") and state=="completed" and not answer:
            if row.cancel_requested:
                state,answer="cancelled",""
            else:
                from .classroom_exchange import publish
                answer, fields = publish(db,row,clip)
                data.update(fields)
        if comparison and state=="completed":
            if row.cancel_requested:
                state,answer="cancelled",""
            else:
                from .study_comparison import publish
                answer, fields = publish(db,row,comparison)
                data.update(fields)
        if located and state == "completed":
            from .study_evidence import publish
            answer, fields = publish(db, row, located)
            data.update(fields)
        elif local_action and state == "completed":
            from .study_chat import local_result
            answer, fields = local_result(db, row)
            data.update(fields)
        if retry_skill and skill and state == "completed":
            data["study_retry"] = skill
        if private_quiz and row.dispatched:
            answer, fields = practice.publish(db, row, state, now_ms())
            data.update(fields)
            products, outputs = [], []
            if state == "failed":
                # No public activity was committed. Make the failed portion
                # resumable without asking the student to reconstruct context.
                count = row.payload["practice"]["count"]
                reason = "出题没有完成。可以只补这次没出好的题。"
                data.update(study_skill="quiz", activity_ids=[], study_issue={"missing": count, "message": reason})
                answer, state, error = reason, "completed", ""
        if skill and row.payload.get("study_product") and state != "cancelled":
            from .study_skills import publish
            activity_id, description = publish(db, row, now_ms())
            if state != "completed":
                # Preserve completed work when a downstream generation fails.
                data["study_issue"] = {"missing": row.payload["practice"]["count"], "message": "学习材料已保留，题目还没出好。"}
                answer, state, error = "可以回复“只补剩下的题”。", "completed", ""
            data["activity_ids"] = [activity_id, *data.get("activity_ids", [])]
            if private_quiz and not any(k != activity_id for k in data["activity_ids"]):
                data.update(study_skill="quiz", study_issue={"missing": row.payload["practice"]["count"],
                    "message": "学习材料已经保留，可以继续补题。"})
            data.setdefault("study_skill", skill)
            answer = description + ("\n\n" + answer if answer else "")
        if row.payload.get("guide_link") and state == "completed":
            from .study_guide import link_activity
            link_activity(db, row, data, now_ms())
        if (row.payload.get("retry_parent") and state == "completed"
                and (data.get("activity_ids") or data.get("study_issue") or data.get("study_retry")
                     or data.get("guide_retry") or data.get("guide_material"))):
            previous = db.execute(select(messages.c.id, messages.c.data).where(
                messages.c.conversation_id == row.conversation_id,
                messages.c.run_id == row.payload["retry_parent"], messages.c.role == "assistant")
                .with_for_update()).first()
            if previous:
                parent = dict(previous.data)
                parent.pop("study_issue", None)
                parent.pop("study_retry", None)
                parent.pop("guide_retry", None)
                parent.pop("guide_recall_ref", None)
                parent.pop("guide_material", None)
                parent.pop("material_pending", None)
                parent["study_resumed"] = key
                db.execute(update(messages).where(messages.c.id == previous.id).values(data=parent))
        if state == "completed" and answer and row.payload.get("check_transfer"):
            data["transfer_reviewed"] = True
        captured = {file["id"]: file for event in outputs if event.kind == "files" for file in event.data.get("files", [])}
        if captured:
            data["files"] = list(captured.values())
        if state == "completed" and row.payload.get("mastery_skip"):
            data["completed_skip"] = row.payload["mastery_skip"]
        if products:
            if row.capability == "deep_research":
                from .research_policy import visible_progress
                for product in products:
                    if product.get("research_outline"):
                        product["research_outline"]["progress"] = visible_progress(db, row)
            data["products"] = products
        # Reuse the existing note/annotation receipt parser for actual learning
        # tool results. It does not infer success from assistant prose.
        from .assistant_api import extract_turn_artifacts
        receipts = []
        for event in outputs:
            if event.kind == "tool" and event.data.get("output"):
                _, found = extract_turn_artifacts({"content": [{"data": event.data}]})
                receipts.extend(found)
        if any(r["kind"] == "reminder" for r in receipts):
            from .advice_api import reminder_views
            goals = reminder_views(db, row.owner, {r["goal_id"] for r in receipts if r["kind"] == "reminder"})
            receipts = [r for r in receipts if r["kind"] != "reminder" or r["goal_id"] in goals]
            if goals and all(r["kind"] == "reminder" for r in receipts):
                from .advice_api import confirmation
                answer = confirmation(row.text, answer, goals.values())
        if receipts:
            data["receipts"] = receipts
        if row.payload.get("background_research") and not row.payload.get("semester"):
            from .research_policy import visible_progress
            data["research_state"] = state
            data["research_progress"] = visible_progress(db, row)
            data["research_from"] = row.payload.get("research_from")
            data["research_outline_items"] = row.payload.get("config", {}).get("confirmed_outline", [])
            if row.payload.get("source"):
                data["research_origin"] = row.payload["source"]
            if state != "completed" and not answer and row.answer:
                answer = "未完成的研究草稿：\n" + row.answer[:18000]
            if state != "completed" and not answer:
                answer = "已取消这次研究，之前的报告仍可查看。" if state == "cancelled" else (
                    error or "这次研究没有完成，可以从原提纲重试。")
        if state == "completed" and not row.cancel_requested and row.payload.get("destination"):
            from .chat_navigation import action as navigation_action
            data["context"] = {"destination":row.payload["destination"]}
            add_event(db,key,"workspace_action", navigation_action(row))
        elif (state == "completed" and not row.cancel_requested and not row.payload.get("background_research")
                and row.payload.get("workspace_ref")
                and (answer or products or receipts) and row.payload.get("prepared")):
            data["context"] = {k: row.payload[k] for k in ("source", "workspace_ref")}
            if row.payload.get("navigation"):
                data["context"]["explicit"]=True
            if action := workspace_context.action_for(db, row):
                add_event(db, key, "workspace_action", action)
        if answer or products or receipts:
            assistant_id = append_message(db, row.conversation_id, uuid5(NAMESPACE_URL, key + ":assistant"), "assistant", answer,
                           data, run=key)
            if state == "completed" and answer and not lesson_change and not exam and not semester and not comparison and not row.payload.get("classroom_question") and not data.get("line_plot"):
                from .experiment_worker import after_reply
                after_reply(db, row, assistant_id, data)
        # DeepTutor persists the grade before generating tutor prose. A later
        # interruption must not undo that committed learner action.
        if products and row.payload.get("mastery_answer"):
            from .followup_evidence import record_grade
            record_grade(db, row, products)
        clean = {}
        if "guide_pages" in row.payload:
            clean["payload"] = {k: v for k, v in row.payload.items() if k not in ("guide_pages", "guide_preview")}
        if row.payload.get("workspace_ref") and row.payload.get("source_info"):
            # The durable reference is live-authorized. Do not keep another
            # copy of a passage or selected text in the finished run.
            info = {k: v for k, v in row.payload["source_info"].items()
                    if k in ("asset_id", "course_id", "page", "pages", "revision", "truncated")}
            clean["payload"] = {**clean.get("payload", row.payload), "source_info": info}
        db.execute(update(runs).where(runs.c.id == key).values(state=state, answer=answer, error=error,
            waiting=None, updated=now_ms(), lease=None, lease_until=0, **clean))
        db.execute(update(conversations).where(conversations.c.id == row.conversation_id).values(updated=now_ms()))
        local_assessment_reply = row.payload.get("assessment_rule") and not row.dispatched
        # An isolated JSON call has no presence in the native agent session.
        # Advance the cursor only over messages that session has really seen.
        local_study = (private_quiz or skill or exam or lesson_change or row.payload.get("semester") or comparison or row.payload.get("classroom_question") or
                       (row.payload.get("method") == "socratic" and not row.dispatched) or
                       row.payload.get("navigation") or row.payload.get("study_action")
                       or row.payload.get("material_pending") or row.payload.get("guide_retry_parent")
                       or (row.payload.get("guide_request") and not row.dispatched))
        if state == "completed" and row.native_ref and row.capability != "schedule" and not local_assessment_reply and not local_study:
            latest = db.scalar(select(messages.c.ordinal).where(messages.c.conversation_id == row.conversation_id,
                messages.c.run_id == key).order_by(messages.c.ordinal.desc()).limit(1)) or 0
            db.execute(update(native_sessions).where(native_sessions.c.id == row.native_ref).values(synced_order=latest))
        if state == "cancelled":
            db.execute(update(commands).where(commands.c.run_id == key, commands.c.kind == "cancel", commands.c.state == "pending").values(state="accepted"))
        db.execute(update(commands).where(commands.c.run_id == key, commands.c.state == "pending").values(state="not_needed"))
        add_event(db, key, "terminal", {"state": state, "answer": answer, "error": error})


def update_reference(key, lease, **values):
    with sessions.begin() as db:
        row = db.execute(select(runs).where(runs.c.id == key, runs.c.lease == lease).with_for_update()).mappings().first()
        if not row:
            raise LeaseLost()
        if row.payload.get("practice"):
            practice.native_session(db, row, values["session_id"])
        else:
            db.execute(update(native_sessions).where(native_sessions.c.id == row.native_ref).values(**values))


def pending_commands(key):
    with sessions() as db:
        return [dict(c) for c in db.execute(select(commands).where(commands.c.run_id == key,
            commands.c.state == "pending").order_by(commands.c.created)).mappings()]


def acknowledge(key, lease, command, accepted):
    with sessions.begin() as db:
        row = db.execute(select(runs).where(runs.c.id == key, runs.c.lease == lease).with_for_update()).mappings().first()
        if not row:
            raise LeaseLost()
        target = db.execute(select(commands).where(commands.c.id == command, commands.c.run_id == key)).mappings().first()
        if not target or target.state != "pending":
            return
        db.execute(update(commands).where(commands.c.id == command).values(state="accepted" if accepted else "rejected"))
        add_event(db, key, "command_ack", {"id": command, "accepted": accepted, "kind": target.kind})
        if accepted and target.kind == "reply":
            db.execute(update(runs).where(runs.c.id == key).values(state="running", waiting=None, updated=now_ms()))
