import base64
import io

import pytest
from fastapi import HTTPException
from PIL import Image

from learning.workbook import Grade, checked_grade, jpeg


@pytest.mark.parametrize("mismatch", [
    dict(status="mistakes", mistakes=[]),
    dict(status="correct", equations=["17x-23=62", "x=4"]),
    dict(status="mistakes", equations=["17x-23=62", "x=5"], mistakes=[
        dict(region=1, wrong="x=5", correct="x=4", reason="err", solution="err")
    ]),
])
def test_never_mark_or_erase_on_conflicting_result(mismatch):
    result = checked_grade(Grade(**{"summary": "test", "mistakes": [], **mismatch}))
    assert result.status == "uncertain" and not result.mistakes


def test_grade_verified_and_does_not_leak_intermediate_equations():
    result = checked_grade(Grade(status="correct", summary="OK", mistakes=[], equations=["17x-23=62","x=5"]))
    assert result.status == "correct"
    assert "equations" not in result.model_dump()


@pytest.mark.parametrize("bad", ["https://example.invalid/", "data:image/jpeg;base64,ZmFrZQ=="])
def test_reject_non_crops(bad):
    with pytest.raises(HTTPException) as exc:
        jpeg(bad)
    assert exc.value.status_code == 422


def test_clean_crop():
    raw = io.BytesIO()
    Image.new("RGB", (65, 24), "white").save(raw, "JPEG")
    clean = jpeg("data:image/jpeg;base64," + base64.b64encode(raw.getvalue() + b"PRIVATE").decode())
    image = base64.b64decode(clean.split(",")[1])
    assert b"PRIVATE" not in image and Image.open(io.BytesIO(image)).size == (65, 24)
