"""Synthetic event contract. No values here are measurements of actual students."""

import json
from uuid import uuid4

import pytest
from productivity_metrics import export


def trial(task, **values):
    record = {
        "participant": str(uuid4()),
        "arm": "alan",
        "task": task,
        "status": "finished",
        "correct": True,
        "prep_ms": 1200,
        "work_ms": 4200,
        "repair_ms": 900,
        "first": "independent",
        "first_correct": True,
        "used_tool": False,
        "clicks": 2,
        "revisits": 1,
        "offers": 0,
        "intrusive": 0,
    }
    return json.dumps({**record, **values})


def test_locating_includes_setup_and_corrections_and_no_identifiers():
    rows = [trial("locate", arm="traditional", required=5, covered=5, turns=8, minimum=5) for _ in range(5)]
    rows.append(
        trial(
            "locate",
            arm="traditional",
            status="timeout",
            correct=False,
            required=5,
            covered=2,
            turns=6,
            minimum=5,
        )
    )
    (result,) = export(rows)
    assert result["total"] == 6 and result["success"] == 5
    assert result["correct_median_ms"] == 6300
    assert result["extra_turns_median"] == 3 and result["coverage"] == 0.9
    assert "participant" not in result and json.loads(rows[0])["participant"] not in str(result)


def test_separate_delayed_recall_without_hints_and_novel_task_with_tools():
    rows = [trial("recall", arm="general", delay_days=8, recovered_ms=2400) for _ in range(5)]
    rows.append(trial("recall", arm="general", delay_days=7, recovered_ms=None, first="hint", used_tool=True))
    rows.extend(
        trial("transfer", offers=1, intrusive=1, used_tool=True, first_correct=False) for _ in range(5)
    )
    result = {r["task"]: r for r in export(rows)}
    a, b = result["recall"], result["transfer"]
    assert a["independent_first"] == a["independent_correct"] == 5 and a["recovered"] == 5
    assert a["recovery_median_ms"] == 2400
    assert b["tool_success"] == b["first_errors"] == 5
    assert b["intrusive"] == b["offers"] == b["active_revisits"] == 5
    assert b["clicks"] == 10 and b["success"] == 5


def test_rejects_sensitive_fields_duplicates_and_inconsistent_counts():
    line = trial("transfer")
    for group in (
        [trial("transfer", name="unwanted detail")],
        [line, line],
        [trial("transfer", intrusive=1)],
        [trial("recall", delay_days=2)],
        [trial("locate", required=2, covered=3, turns=1, minimum=1)],
    ):
        with pytest.raises(ValueError) as error:
            export(group)
        assert "unwanted detail" not in str(error.value)
    assert not export([line])


def test_rates_keep_abandonment_tool_use_and_exposure_denominators_separate():
    rows = [
        trial(
            "transfer", used_tool=False, first="none", first_correct=None, status="abandoned", correct=False
        ),
        trial("transfer", used_tool=True, first="tool", first_correct=False, offers=2, intrusive=1),
        trial("transfer", first="hint", first_correct=True),
        trial("transfer", first="independent", first_correct=True),
        trial("transfer", first="independent", first_correct=False, correct=False),
    ]
    (result,) = export(rows)
    assert result["success_rate"] == 3 / 5
    assert result["tool_success"] == 1 and result["tool_used"] == 1
    assert result["first_hint"] == 1 and result["first_tool"] == 1
    assert result["independent_accuracy"] == 1 / 2
    assert result["first_error_rate"] == 2 / 4 and result["intrusive_rate"] == 1 / 2
    (no_basis,) = export([trial("transfer", first="none", first_correct=None) for _ in range(5)])
    assert all(no_basis[k] is None for k in ("independent_accuracy", "first_error_rate", "intrusive_rate"))
