"""Synthetic handwriting only. Every PostgreSQL write is in an outer rollback."""
from datetime import datetime, timedelta, timezone
from fractions import Fraction
import re
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from learning import classroom_schema, ink_practice as practice  # noqa: F401
from learning.auth import current
from learning.db import Asset, InkPractice, User, database, engine, uid

ROOT = "/api/workspace/ink-practice"
TRANSPOSE = "4x+6=22\n4x=28\nx=7"
EXTRA = "4x=28\nx=±7"
BOTH = "4x+6=22\n4x=28\nx=±7"


def equation(question):
    a, b, rhs = re.fullmatch(r"解方程：(-?\d+)x([+-]\d+)?=(-?\d+)", question).groups()
    return int(a), int(b or 0), int(rhs)


def solution(question):
    a, b, rhs = equation(question)
    return Fraction(rhs - b, a)


def assert_graded_steps(receipt, submitted):
    steps = receipt["steps"]
    assert steps == practice.solve_steps("x", *equation(submitted["question"]))
    assert 2 <= len(steps) <= 3
    assert any(step.get("emphasis") is True for step in steps)
    assert all(step["label"].strip() and step["formula"].strip()
               and not re.search(r"[$\r\n]", step["formula"]) for step in steps)
    assert "steps" not in receipt["item"] and "diagnosis" not in receipt["item"]


@pytest.fixture
def world(monkeypatch):
    if (engine.url.host, engine.url.port) != ("127.0.0.1", 55437):
        pytest.skip("Use the isolated local PostgreSQL instance")
    with engine.connect() as conn:
        tx = conn.begin()
        try:
            with Session(bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False) as db:
                owner, other, asset, hidden = (uid() for _ in range(4))
                db.add_all([User(id=k, name=uid(), password_hash="no-login") for k in (owner, other)])
                db.flush()
                db.add_all([Asset(id=asset, owner=owner, name="math.pdf", size=1),
                            Asset(id=hidden, owner=owner, name="copy.pdf", size=1, internal_snapshot=True)])
                db.commit()
                user = SimpleNamespace(id=owner)
                state = SimpleNamespace(db=db, owner=owner, other=other, user=user, asset=asset, hidden=hidden,
                                        time=datetime(2026, 5, 23, 11, tzinfo=timezone.utc))
                monkeypatch.setattr(practice, "now", lambda: state.time)
                app = FastAPI()
                app.include_router(practice.router)
                app.dependency_overrides[current] = lambda: user
                app.dependency_overrides[database] = lambda: db
                with TestClient(app) as client:
                    state.client = client
                    yield state
        finally:
            tx.rollback()


def save(world, transcript, **fields):
    data = {"id": uid(), "transcript": transcript, **fields}
    response = world.client.post(ROOT, json=data)
    assert response.status_code == 200, response.text
    return response.json()


def submit(world, item, answer):
    return world.client.post(f"{ROOT}/{item['id']}/attempt",
                             json={"revision": item["revision"], "answer": str(answer)})


@pytest.mark.parametrize("kind", ["transpose", "extra_roots", "equivalence"])
def test_local_variants_are_solvable_and_change(kind):
    key, previous = uid(), None
    for revision in range(1, 51):
        equation, target, *_ = practice.variant(key, revision, kind)
        assert target == solution("解方程：" + equation)
        assert target and target != previous
        assert (kind == "extra_roots") == bool(re.fullmatch(r"\d+x=-?\d+", equation))
        previous = target


def test_legacy_receipt_reconstructs_previous_category_on_rotation_wrap():
    key = uid()
    row = SimpleNamespace(id=key, revision=4, kinds=["transpose", "extra_roots", "equivalence"],
                          current_kind="transpose", last_attempt={"verdict": "correct", "feedback": "旧回执"})
    previous = practice.variant(key, 3, "equivalence")[0]
    details = practice.attempt_details(row, solution("解方程：" + previous), False)
    assert details == {"steps": practice.solve_steps("x", *equation("解方程：" + previous))}
    assert row.last_attempt == {"verdict": "correct", "feedback": "旧回执"}


def test_confirmation_rechecks_math_and_rejects_forged_fields(world):
    for payload in [{"transcript": "4x=28\nx=7"}, {"transcript": "不能确认"},
                    {"transcript": EXTRA, "kind": "transpose"}, {"transcript": EXTRA, "image": "ignored"},
                    {"transcript": EXTRA, "page": 0}]:
        assert world.client.post(ROOT, json={"id": uid(), **payload}).status_code == 422
    assert world.client.get(ROOT).json() == []
    body = dict(id=uid(), transcript=TRANSPOSE, asset=world.asset, page=1)
    first = save(world, **body)
    assert first == save(world, **body)
    assert first["kind"] == "transpose" and first["revision"] == 1 and first["due"]
    assert "transcript" not in first and "fingerprint" not in first and "steps" not in first
    for change in (dict(transcript=EXTRA), dict(page=2)):
        assert world.client.post(ROOT, json={**body, **change}).status_code == 409
    stored = world.db.scalars(select(InkPractice).where(InkPractice.owner == world.owner)).one()
    assert TRANSPOSE not in vars(stored).values()
    world.db.execute(delete(Asset).where(Asset.id == world.asset))
    world.db.commit()
    assert world.client.get(ROOT).json() == []


def test_distinct_mistakes_rotate_before_spacing(world):
    first = save(world, BOTH)
    assert first["kinds"] == ["transpose", "extra_roots"]
    assert len(first["titles"]) == 2 and first["title"] == first["titles"][0]
    accepted = submit(world, first, solution(first["question"])).json()
    assert_graded_steps(accepted, first)
    assert submit(world, first, solution(first["question"])).json() == accepted
    second = accepted["item"]
    assert second["kind"] == "extra_roots" and second["due"] and second["passed"] == 1
    answer = f"x=±{abs(solution(second['question']))}"
    wrong = submit(world, second, answer).json()
    assert_graded_steps(wrong, second)
    assert submit(world, second, answer).json() == wrong
    assert wrong["verdict"] == "incorrect" and "只有一个解" in wrong["feedback"]
    assert "只有一个解" in wrong["diagnosis"] and "两个值" in wrong["diagnosis"]
    assert wrong["item"]["passed"] == 0 and wrong["item"]["kind"] == "extra_roots"
    assert wrong["item"]["question"] != second["question"]
    assert datetime.fromisoformat(wrong["item"]["due_at"]) == world.time + timedelta(minutes=10)
    third = save(world, "3x=12\nx=6\nx=8")
    assert third["kinds"] == ["equivalence"]
    assert world.client.get(ROOT).json() == [third, wrong["item"]]


def test_attempt_retries_dont_score_twice_and_invalid_input_keeps_question(world):
    first = save(world, TRANSPOSE)
    for answer in ("2x=4", "x=4\nx=7", "x=1/0", "0.25+2", "y=5", ""):
        assert submit(world, first, answer).status_code == 422
    assert world.client.get(ROOT).json() == [first]
    target = solution(first["question"])
    result = submit(world, first, f"x = {2 * target}/2").json()
    assert result["verdict"] == "correct" and result["feedback"]
    assert_graded_steps(result, first)
    stored = world.db.get(InkPractice, (world.owner, first["id"]))
    assert "steps" not in stored.last_attempt
    assert submit(world, first, target).json() == result
    assert submit(world, first, target + 1).status_code == 409
    assert result["item"] == save(world, TRANSPOSE, id=first["id"])
    assert result["item"]["passed"] == 1 and result["item"]["revision"] == 2
    assert not result["item"]["due"] and world.client.get(ROOT + "?due_only=true").json() == []
    world.time += timedelta(days=1)
    active = world.client.get(ROOT + "?due_only=true").json()
    assert len(active) == 1 and active[0]["due"]
    latest = submit(world, active[0], solution(active[0]["question"])).json()["item"]
    assert datetime.fromisoformat(latest["due_at"]) == world.time + timedelta(days=3)
    assert submit(world, first, target).status_code == 409
    assert world.client.get(ROOT).json() == [latest]


def test_diagnosis_checks_submitted_answer_without_repeating_steps(world):
    first = save(world, TRANSPOSE)
    response = submit(world, first, "x=1/2").json()
    a, b, rhs = equation(first["question"])
    assert response["diagnosis"] == f"代入原式后左边为 {Fraction(a, 2) + b}，右边为 {rhs}。"
    assert_graded_steps(response, first)
    assert submit(world, first, "0.5").json() == response
    stored = world.db.get(InkPractice, (world.owner, first["id"]))
    assert "diagnosis" not in stored.last_attempt


def test_owner_isolation_and_deletion(world):
    first = save(world, TRANSPOSE, asset=world.asset, page=1)
    assert world.client.post(ROOT, json=dict(id=uid(), transcript=EXTRA, asset=world.hidden)).status_code == 404
    world.user.id = world.other
    assert world.client.get(ROOT).json() == []
    assert world.client.post(ROOT, json=dict(id=uid(), transcript=EXTRA, asset=world.asset)).status_code == 404
    assert submit(world, first, "3").status_code == 404
    path = ROOT + "/" + first["id"]
    assert world.client.delete(path).status_code == 204
    second = save(world, EXTRA, id=first["id"])
    assert second["kind"] == "extra_roots"
    assert world.client.delete(path).status_code == 204
    assert world.client.get(ROOT).json() == []
    world.user.id = world.owner
    assert world.client.get(ROOT).json() == [first]
    assert world.client.delete(path).status_code == 204
    assert world.client.get(ROOT).json() == []


def test_answer_parser_accepts_exact_values_and_explicit_both_signs():
    assert practice.parse_answer("x ＝ −3 ÷ 2") == (Fraction(-3, 2), False)
    assert practice.parse_answer("-1.50") == (Fraction(-3, 2), False)
    assert practice.parse_answer("x=+/-7") == (7, True)


def university_answer(item):
    """Solve the public exercise independently, without reading the engine or its seed."""
    assert not {"answer", "answer_tex", "checks", "steps", "diagnosis", "solution", "feedback",
                "last_attempt", "verdict", "transcript"}.intersection(item)
    assert item["answer_hint"] and item["question_tex"]
    topic, problem = item["question"].split("：")
    assert topic == item["topic"]
    if item["kind"] == "derivative":
        n, m = map(int, re.fullmatch(r"\((\d+)\*x\+(\d+)\)\^2", problem).groups())
        assert item["question_tex"] == rf"\frac{{d}}{{dx}}({n}x+{m})^2"
        return f"{2*n*n}*x+{2*n*m}"
    assert item["kind"] == "system"
    total, delta = map(int, re.fullmatch(r"\[1,1,(-?\d+);1,-1,(-?\d+)\]", problem).groups())
    assert item["question_tex"] == rf"\begin{{cases}}x+y={total}\\x-y={delta}\end{{cases}}"
    return f"[{Fraction(total+delta, 2)},{Fraction(total-delta, 2)}]"


@pytest.mark.parametrize("kind,transcript,unsupported,wrong", [
    ("derivative", "求导：sin(2*x)\ny'=cos(2*x)", "q(x)", "0"),
    ("system", "线性方程组：[2,1,5;1,-1,1]\nx=1,y=2", "[2]", "[0,0]"),
])
def test_university_exercise_wrong_then_correct_with_replays(world, kind, transcript, unsupported, wrong):
    first = save(world, transcript)
    assert first["kind"] == kind and first["kinds"] == [kind]
    assert first["due"] and first["passed"] == 0
    first_answer = university_answer(first)
    assert submit(world, first, unsupported).status_code == 422
    assert world.client.get(ROOT).json() == [first]

    receipt = submit(world, first, wrong).json()
    assert receipt["verdict"] == "incorrect" and receipt["diagnosis"] and receipt["answer_tex"]
    assert any(step.get("emphasis") for step in receipt["steps"])
    assert submit(world, first, wrong).json() == receipt
    assert submit(world, first, first_answer).status_code == 409
    retry = receipt["item"]
    assert retry["revision"] == 2 and retry["passed"] == 0
    assert not retry["due"] and datetime.fromisoformat(retry["due_at"]) == world.time + timedelta(minutes=10)
    assert world.client.get(ROOT + "?due_only=true").json() == []
    assert retry["question"] != first["question"]

    world.time += timedelta(minutes=10)
    active, = world.client.get(ROOT + "?due_only=true").json()
    assert active == {**retry, "due": True}
    answer = university_answer(active)
    assert answer != first_answer
    accepted = submit(world, active, answer).json()
    assert accepted["verdict"] == "correct" and accepted["answer_tex"]
    assert accepted["steps"] != receipt["steps"]
    assert submit(world, active, answer).json() == accepted
    assert submit(world, active, wrong).status_code == 409
    next_item = accepted["item"]
    assert next_item["revision"] == 3 and next_item["passed"] == 1
    assert datetime.fromisoformat(next_item["due_at"]) == world.time + timedelta(days=1)
    assert world.client.get(ROOT).json() == [next_item]
    university_answer(next_item)
    row = world.db.get(InkPractice, (world.owner, first["id"]))
    assert set(row.last_attempt) == {"fingerprint", "verdict", "feedback"}


def test_university_confirmation_checks_owner_and_transcript(world):
    transcript = "线性方程组：[2,1,5;1,-1,1]\n[1,2]"
    body = dict(id=uid(), transcript=transcript, asset=world.asset, page=2)
    first = save(world, **body)
    assert save(world, **body) == first
    assert world.client.post(ROOT, json={**body, "transcript": transcript + "0"}).status_code == 409
    correct = "线性方程组：[2,1,5;1,-1,1]\n[2,1]"
    assert world.client.post(ROOT, json={**body, "id": uid(), "transcript": correct}).status_code == 422
    world.user.id = world.other
    assert world.client.get(ROOT).json() == []
    assert world.client.post(ROOT, json=body).status_code == 404
    assert submit(world, first, university_answer(first)).status_code == 404
    world.user.id = world.owner
    assert world.client.get(ROOT).json() == [first]
