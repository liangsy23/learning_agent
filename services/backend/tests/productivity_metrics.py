"""Offline pilot export. Deliberately has no application, DB or network dependency."""

import argparse
import csv
from collections import defaultdict
from pathlib import Path
from statistics import median
from typing import Annotated, Literal

from pydantic import (
    UUID4,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    model_validator,
)

Count = Annotated[int, Field(ge=0, le=1_000_000)]
Millis = Annotated[int, Field(ge=0, le=86_400_000)]
MIN_GROUP = 5


class Trial(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    participant: UUID4
    arm: Literal["traditional", "general", "alan"]
    task: Literal["locate", "recall", "transfer"]
    status: Literal["finished", "timeout", "abandoned"]
    correct: bool
    prep_ms: Millis
    work_ms: Millis
    repair_ms: Millis
    first: Literal["independent", "hint", "solution", "tool", "guess", "unknown", "none"]
    first_correct: bool | None
    used_tool: bool
    clicks: Count
    revisits: Count
    offers: Count
    intrusive: Count
    required: Count | None = None
    covered: Count | None = None
    turns: Count | None = None
    minimum: Count | None = None
    delay_days: int | None = None
    recovered_ms: Millis | None = None

    @model_validator(mode="after")
    def consistent(self):
        if self.correct and self.status != "finished":
            raise ValueError("An incomplete task cannot be successful")
        if (self.first == "none") != (self.first_correct is None) or self.intrusive > self.offers:
            raise ValueError("Inconsistent attempts or interruption counts")
        if self.first == "tool" and not self.used_tool:
            raise ValueError("Missing evidence of tool use")
        locating = (self.required, self.covered, self.turns, self.minimum)
        if self.task == "locate":
            if None in locating or not self.required or self.covered > self.required:
                raise ValueError("Missing or invalid location data")
        elif any(v is not None for v in locating):
            raise ValueError("Unexpected location data")
        if self.task == "recall":
            if self.delay_days not in (7, 8, 9) or (self.recovered_ms or 0) > self.elapsed:
                raise ValueError("Delayed recall must be observed on day 7 to 9")
        elif self.delay_days is not None or self.recovered_ms is not None:
            raise ValueError("Unexpected delayed recall data")
        return self

    @property
    def elapsed(self):
        return self.prep_ms + self.work_ms + self.repair_ms


def middle(xs):
    return median(xs) if xs else None


def summarize(arm, task, rows):
    done = [r for r in rows if r.correct]
    unaided = [r for r in rows if r.first == "independent"]
    recovered = [r.recovered_ms for r in rows if r.recovered_ms is not None]
    locating = task == "locate"
    answered = sum(r.first_correct is not None for r in rows)
    first_errors = sum(r.first_correct is False for r in rows)
    independent_correct = sum(r.first_correct for r in unaided)
    offers = sum(r.offers for r in rows)
    intrusive = sum(r.intrusive for r in rows)
    return {
        "arm": arm,
        "task": task,
        "total": len(rows),
        "finished": sum(r.status == "finished" for r in rows),
        "timeout": sum(r.status == "timeout" for r in rows),
        "abandoned": sum(r.status == "abandoned" for r in rows),
        "success": len(done),
        "success_rate": len(done) / len(rows),
        "tool_used": sum(r.used_tool for r in rows),
        "tool_success": sum(r.used_tool for r in done),
        "correct_median_ms": middle([r.elapsed for r in done]),
        "extra_turns_median": middle([max(0, r.turns - r.minimum) for r in done]) if locating else None,
        "coverage": sum(r.covered for r in rows) / sum(r.required for r in rows) if locating else None,
        "independent_first": len(unaided),
        "independent_correct": independent_correct,
        "independent_accuracy": independent_correct / len(unaided) if unaided else None,
        **{
            "first_" + label: sum(r.first == label for r in rows)
            for label in ("hint", "solution", "tool", "guess", "unknown")
        },
        "first_errors": first_errors,
        "first_error_rate": first_errors / answered if answered else None,
        "no_answer": sum(r.first_correct is None for r in rows),
        "recovered": len(recovered) if task == "recall" else None,
        "recovery_median_ms": middle(recovered),
        "clicks": sum(r.clicks for r in rows),
        "active_revisits": sum(r.revisits for r in rows),
        "offers": offers,
        "intrusive": intrusive,
        "intrusive_rate": intrusive / offers if offers else None,
    }


def export(lines):
    arms, seen, groups = {}, set(), defaultdict(list)
    for n, line in enumerate(lines, 1):
        try:
            row = Trial.model_validate_json(line)
        except ValidationError:
            raise ValueError(f"Trial {n} has invalid fields or values") from None
        key = (row.participant, row.task)
        if key in seen or arms.setdefault(row.participant, row.arm) != row.arm:
            raise ValueError(f"Duplicate task or changed study arm at line {n}")
        seen.add(key)
        groups[row.arm, row.task].append(row)
    return [
        summarize(arm, task, rows) for (arm, task), rows in sorted(groups.items()) if len(rows) >= MIN_GROUP
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with args.input.open(encoding="utf-8") as events:
        results = export(events)
    if not results:
        raise SystemExit("No group with at least five distinct participants. No file written.")
    with args.output.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=results[0])
        writer.writeheader()
        writer.writerows(results)
    print(f"Exported {len(results)} aggregate rows. Small groups suppressed.")


if __name__ == "__main__":
    main()
