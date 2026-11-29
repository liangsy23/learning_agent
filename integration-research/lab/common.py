import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def fixture(name):
    return json.loads((ROOT / "shared-fixtures" / (name + ".json")).read_text())


def context(student):
    return {
        "student": student,
        "course": fixture("course"),
        "lesson": fixture("lesson"),
        "record": fixture("learning-records")[student],
    }


def decide(data):
    record = data["record"]
    segment = data["lesson"]["transcript"][0]
    notify = (
        record["repeated_difficulty"] == "conditional-entropy-weighting"
        and bool(record["evidence"])
        and not record["independent_correct"]
    )
    return dict(
        data,
        notify=notify,
        advice=(
            f"下节课前回听 {segment['start']}–{segment['end']}，对照{data['course']['materials']['slides']}，"
            "先计算 H(X|Y=y)，再用 P(Y=y) 加权求 H(X|Y)。"
            if notify
            else "本次无需基础复习提醒。"
        ),
    )


def authorize(header):
    import secrets
    from fastapi import HTTPException

    if not secrets.compare_digest(header, "Bearer " + os.environ["LAB_TICKET"]):
        raise HTTPException(403)
