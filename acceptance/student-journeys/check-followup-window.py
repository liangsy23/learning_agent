"""Validate next-day optional practice on real migrated grades in a QA database.

Use the installed application inside its local QA backend container. Each user
choice runs in a separate transaction with the same persisted initial state.
Only the recommendation router clock is controlled. SQL changes are rolled back.
No model, phone, wall-clock or scheduler observation is inferred from this probe.
"""
import argparse
from contextlib import ExitStack
from datetime import datetime, timedelta
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace
from uuid import UUID
from unittest.mock import patch
from zoneinfo import ZoneInfo


def inside(data):
    from fastapi.testclient import TestClient
    from sqlalchemy import func, select
    from sqlalchemy.orm import Session
    from learning import advice_api, followup_api
    from learning.advice_schema import deliveries, outbox
    from learning.agent_schema import conversations, messages
    from learning.agent_ui_schema import preferences
    from learning.db import database, engine
    from learning.followup_schema import attempts, recommendations
    from learning.main import app

    outcome = {"checks": {}, "branches": {},
               "clock": "application recommendation/appointment clocks only",
               "notification_scope": "delivery table and inbox only; device notification requires separate UI check"}
    def check(name, value):
        outcome["checks"][name] = bool(value)
        if not value:
            raise AssertionError(name)
    def counts(connection, owner):
        tables = {
            "messages": select(func.count()).select_from(messages.join(conversations)).where(conversations.c.owner == owner),
            "conversations": select(func.count()).select_from(conversations).where(conversations.c.owner == owner),
            "inbox_records": select(func.count()).select_from(outbox).where(outbox.c.owner == owner),
            "delivery_records": select(func.count()).select_from(deliveries).where(deliveries.c.owner == owner),
            "main_selection": select(preferences.c.conversation_id).where(preferences.c.owner == owner),
        }
        return {key: connection.scalar(stmt) for key, stmt in tables.items()}
    def get_rows(client, path):
        response = client.get(path)
        response.raise_for_status()
        return response.json()
    def get_ids(client, path):
        return sorted(str(row["id"]) for row in get_rows(client, path))
    def auth(stack, account):
        c = stack.enter_context(TestClient(app, headers={"X-Learning-Client": "1"}))
        r = c.post("/api/login", params={"mobile": True}, json=account)
        r.raise_for_status()
        c.headers["Authorization"] = "Bearer " + r.json()["token"]
        return c
    def observe(conn, client, owner):
        result = counts(conn, owner)
        result.update(goals=get_ids(client, "/api/advice/goals"),
                      tasks=get_ids(client, "/api/agent/schedules"),
                      inbox=get_ids(client, "/api/advice/inbox"))
        return result
    def active(client):
        return get_rows(client, "/api/advice/recommendations")
    with engine.connect() as db:
        original = db.execute(select(recommendations).where(
            recommendations.c.evidence_id == data["wrong_run"])).mappings().one()
        original = dict(original)
        wrong = db.execute(select(attempts).where(attempts.c.run_id == data["wrong_run"])).mappings().one()
        correct = db.execute(select(attempts).where(attempts.c.run_id == data["correct_run"])).mappings().one()
        check("completed_correct_and_wrong_backfilled", wrong.correct is False and correct.correct is True)
        check("correct_did_not_create_recommendation", not db.scalar(select(recommendations.c.id).where(
            recommendations.c.evidence_id == data["correct_run"])))
        check("different_owners_and_courses", wrong.owner != correct.owner and wrong.course_id != correct.course_id)
        if data.get("partial_run"):
            partial = db.execute(select(attempts).where(attempts.c.run_id == data["partial_run"])).mappings().one()
            check("final_partial_preserves_undecided_grade", partial.correct is None and bool(partial.feedback))
            check("partial_did_not_create_recommendation", not db.scalar(select(recommendations.c.id).where(
                recommendations.c.evidence_id == partial.run_id)))
        recommendation_id = original["id"]
        due = original["available_at"]
        zone = ZoneInfo(data["timezone"])
        expected = datetime.fromtimestamp(wrong.graded_at, zone).replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        check("due_at_student_local_next_midnight", int(expected.timestamp()) == due)
        outcome["available_at"] = due
        outcome["available_local"] = expected.isoformat()
    for branch in ("skip", "ignore", "schedule"):
        with ExitStack() as stack:
            conn = stack.enter_context(engine.connect().execution_options(isolation_level="REPEATABLE READ"))
            transaction = conn.begin()
            stack.callback(transaction.rollback)
            def dependency():
                with Session(bind=conn, join_transaction_mode="create_savepoint") as session:
                    yield session
            stack.enter_context(patch.dict(app.dependency_overrides, {database: dependency}))
            instant = [due - 1]
            clock = SimpleNamespace(time=lambda: instant[0])
            stack.enter_context(patch.object(followup_api, "time", clock))
            stack.enter_context(patch.object(advice_api, "time", clock))
            a = auth(stack, data["accounts"][0])
            b = auth(stack, data["accounts"][1])
            check(branch + "_owners_match", get_rows(a, "/api/me")["id"] == wrong.owner and
                  get_rows(b, "/api/me")["id"] == correct.owner)
            before = observe(conn, a, wrong.owner)
            check(branch + "_hidden_day_before", recommendation_id not in [row["id"] for row in active(a)])
            base = "/api/advice/recommendations/" + recommendation_id
            check(branch + "_early_start_rejected", a.post(base + "/start").status_code == 409)
            instant[0] = due
            check(branch + "_wrong_visible_once", [r["id"] for r in active(a)].count(recommendation_id) == 1)
            check(branch + "_correct_feed_absent", not active(b))
            check(branch + "_cross_account_open_rejected", b.post(base + "/start").status_code == 404)
            after_show = observe(conn, a, wrong.owner)
            check(branch + "_zero_unsolicited_changes", before == after_show)
            if branch == "ignore":
                for _ in range(2):
                    answer = a.post(base + "/ignore")
                    check("ignore_idempotent", answer.status_code == 200 and answer.json().get("state") == "ignored")
                instant[0] += 86400
                check("ignore_does_not_reappear", recommendation_id not in [r["id"] for r in active(a)])
                check("ignore_no_side_effects", observe(conn, a, wrong.owner) == before)
            if branch == "schedule":
                appointments = [a.post(base + "/schedule", json={"remind_at": due + 72000}) for _ in range(2)]
                for response in appointments:
                    response.raise_for_status()
                first, repeated = (r.json() for r in appointments)
                check("schedule_once_with_explicit_time", first["id"] == repeated["id"] and
                      first.get("recommendation_id") == recommendation_id and first["remind_at"] == due + 72000)
                scheduled = observe(conn, a, wrong.owner)
                check("schedule_one_new_goal_only", set(scheduled["goals"]) == set(before["goals"]) | {first["id"]}
                      and all(before[k] == scheduled[k] for k in before if k != "goals"))
                check("scheduled_item_leaves_recommendations", recommendation_id not in [r["id"] for r in active(a)])
                path = "/api/advice/goals/" + first["id"]
                moved = a.patch(path, json={"remind_at": due + 75000})
                check("reschedule_same_goal", moved.status_code == 200 and moved.json()["remind_at"] == due + 75000)
                check("explicit_cancel", a.delete(path).status_code == 204 and observe(conn, a, wrong.owner) == before)
            if branch == "skip":
                instant[0] += 86400
                check("unopened_single_optional_card", [r["id"] for r in active(a)].count(recommendation_id) == 1)
                check("unopened_no_overdue_or_nag", observe(conn, a, wrong.owner) == before)
            outcome["branches"][branch] = {"clock_before": due - 1, "clock_at": due,
                "rollback": "outer_transaction", "after_show_minus_before": {
                    k: (len(after_show[k]) - len(before[k]) if isinstance(before[k], list)
                        else after_show[k] - before[k] if isinstance(before[k], int)
                        else int(after_show[k] != before[k])) for k in before}}
    with engine.connect() as db:
        row = db.execute(select(recommendations).where(recommendations.c.id == recommendation_id)).mappings().one()
        check("original_recommendation_unchanged_after_branches", dict(row) == original)
    return outcome


def host(args):
    import shutil
    creds = json.loads(args.credentials.read_text(encoding="utf-8"))
    if args.container != "alan-parity-app-backend-1" or creds["origin"] != "http://127.0.0.1:18010":
        raise ValueError("Use the isolated local QA project")
    if not args.out.resolve().is_relative_to((Path.cwd() / ".local").resolve()):
        raise ValueError("Store private receipts under .local")
    wrong = json.loads((args.source / "anchors.json").read_text(encoding="utf-8"))["runs"]["wrong-answer"]
    correct = json.loads((args.control / "answer-run.json").read_text(encoding="utf-8"))["id"]
    config = {"wrong_run": str(UUID(wrong)), "correct_run": str(UUID(correct)),
              "accounts": creds["accounts"], "timezone": "Asia/Shanghai"}
    if args.partial:
        partial = json.loads((args.partial / "answer-run.json").read_text(encoding="utf-8"))["id"]
        raw = json.loads((args.partial / "answer-conversation.json").read_text(encoding="utf-8"))
        grades = [p["mastery_grade"] for m in raw["messages"] if m.get("run_id") == partial
                  for p in m["data"].get("products", []) if p.get("mastery_grade")]
        if not any(g.get("is_correct") is None and g.get("result") == "partial" and g.get("final", True) for g in grades):
            raise ValueError("The optional control must contain a genuine final partial grade")
        config["partial_run"] = str(UUID(partial))
    program = "import sys,json; data=json.load(sys.stdin); exec(compile(data['code'], '<followup-window>', 'exec'), {'__name__':'__main__','inside_config':data['config']})"
    docker = args.docker or shutil.which("docker")
    if not docker:
        raise ValueError("Pass --docker with the registered Docker CLI path")
    output = subprocess.run([docker, "exec", "-i", args.container, "python", "-c", program],
        input=json.dumps({"config": config, "code": Path(__file__).read_text(encoding="utf-8")}, ensure_ascii=True),
        capture_output=True, encoding="utf-8", timeout=220)
    args.out.mkdir(parents=True, exist_ok=True)
    if output.returncode:
        (args.out / "failed.log").write_text(output.stderr, encoding="utf-8")
        raise RuntimeError("QA window check failed, see private failed.log")
    result = json.loads(output.stdout.strip().splitlines()[-1])
    (args.out / "results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{len(result['checks'])} verified checks; isolated QA database state preserved")


if __name__ == "__main__":
    if "inside_config" in globals():
        print(json.dumps(inside(inside_config)))  # supplied at the private Docker stdin boundary
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        for key in ("credentials", "source", "control", "out"):
            parser.add_argument("--" + key, required=True, type=Path)
        parser.add_argument("--container", default="alan-parity-app-backend-1")
        parser.add_argument("--docker")
        parser.add_argument("--partial", type=Path, help="optional control with a final partial native grade (migration 0016+)")
        host(parser.parse_args())
