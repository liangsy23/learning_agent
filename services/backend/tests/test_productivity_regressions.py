"""Red cases owned by P0. Run explicitly before each capability lands."""
from uuid import uuid4

from productivity_fixture import transcript


def test_p1_cross_batch_revision():
    from learning.lesson_requirements import extract_requirements
    items = extract_requirements(transcript(correction=True), "史密斯圆图")
    required = [row for row in items if row["action"] == "derive" and row["status"] == "active"]
    assert len(required) == 1 and required[0]["required"] is True
    assert required[0]["segment"] > 60 and required[0]["quote"] in transcript(True)[-1]["text"]


def test_p2_hiding_memory_overrides_verified_answers(monkeypatch):
    from learning.attempt_evidence import evidence_for
    from learning.db import sessions
    monkeypatch.setenv("LEARNING_SHARED_MEMORY", "false")
    with sessions() as db:
        assert evidence_for(db, str(uuid4())) == []


def test_p3_compensation_is_not_a_match():
    from learning.experiment_catalog import impedance
    result = impedance(30, 40, -40)
    assert result["real"] == -0.25 and not result["matched"]
    assert abs(result["swr"] - 5 / 3) < 1e-10
