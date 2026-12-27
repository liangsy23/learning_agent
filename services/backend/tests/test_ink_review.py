"""Synthetic crops and HTTP stubs only. No database or model service is contacted."""
import base64
import io
import json
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image, PngImagePlugin
import pytest

from learning import ink_review
from learning.auth import current
from learning.db import database
from learning.ink_review import TITLES, review_transcript, review_vision


PATH = "/api/workspace/ink-review"
SAMPLE = "4x+6=22\n4x=28\nx=±7"
ROWS = [{"text": equation, "box": [0.1, y, 0.55, 0.2]}
        for equation, y in zip(SAMPLE.splitlines(), (0.05, 0.35, 0.65))]


def labels(result):
    return [(e["line"], e["kind"]) for e in result["issues"]]


def test_adjacent_diagnostics_also_refer_to_original_problem():
    result = review_transcript(SAMPLE)
    assert result["source"] == "manual" and result["model"] == "人工核对"
    assert result["rows"] == [{"text": s, "box": None} for s in SAMPLE.splitlines()]
    assert labels(result) == [(2, "transpose"), (3, "extra_roots")]
    first, second = result["issues"]
    assert "16" in first["explanation"] and "28" in first["explanation"]
    assert "x = 7" in second["explanation"] and "x = 4" in second["explanation"]
    for issue in result["issues"]:
        assert issue["title"] == TITLES[issue["kind"]] and issue["hint"]
        assert issue["hint"] != issue["explanation"]


@pytest.mark.parametrize(("text", "expected"), [
    ("4x+6=22\n4x=28\nx=+7", [(2, "transpose")]),
    ("3×q−5＝14\n3q=14−5\n3q=9\nq=(±)3", [(2, "transpose"), (4, "extra_roots")]),
    ("5z=20\nz=±4", [(2, "extra_roots")]),
    ("3y=15\ny=+/-5", [(2, "extra_roots")]),
    ("3y=15\ny=(±5)", [(2, "extra_roots")]),
    ("3y=15\ny=\\pm 5", [(2, "extra_roots")]),
    ("-3x-2=4\n-3x=6\nx=−2", []),
    ("2t=0\nt=±0", []),
    ("原题：2t=-8\nt=±4", [(2, "extra_roots")]),
    ("4x=28\nx=+7", []),
    ("3x=12\nx=6", [(2, "equivalence")]),
    ("4x+1=11\n4x=10\nx=5/2", []),
    ("4x + 6 = 22\n4x=22-6\nx = 4", []),
])
def test_equivalence_checks_are_independent_of_numbers_and_symbol(text, expected):
    result = review_transcript(text)
    assert labels(result) == expected
    assert result["status"] == ("issues" if expected else "consistent")


@pytest.mark.parametrize("text", ["", "x=4", "x²=4\nx=±2", "x+y=4\nx=4", "2x=14\ny=7",
                                  "x=±7\nx=7", "x=2\nx=+-2", "x=3\n?\nx=9", "2x=1 4\nx=7",
                                  "x=4\nx=1/0", "2x=8\nx=4 or x=5"])
def test_unsupported_work_never_gets_a_grade(text):
    result = review_transcript(text)
    assert result["status"] == "uncertain" and not result["issues"]


@pytest.mark.parametrize("box", [None, [-0.1, 0, 0.8, 0.3], [0.2, 0.8, 0.6, 0.5],
                                 [0, 0, 0, 0.5], [True, 0, 0.5, 0.5], [0.1, 0.3]])
def test_missing_geometry_has_no_invented_coordinates(box):
    result = review_vision("stub", [ROWS[0], dict(ROWS[1], box=box), ROWS[2]])
    assert result["status"] == "issues" and result["rows"][1]["box"] is None
    assert "手动定位" in result["message"]


def test_uncertain_transcription_or_row_order_cannot_assert_an_error():
    for rows in (ROWS[::-1], [dict(ROWS[0], uncertain=True), *ROWS[1:]]):
        result = review_vision("stub", rows)
        assert result["status"] == "uncertain" and not result["issues"]
        assert all(row["box"] is None for row in result["rows"])
    assert review_vision("stub", ROWS, uncertain=True)["status"] == "uncertain"


@pytest.fixture
def api(monkeypatch):
    """Run just the router. Commands in synthetic model replies have no tools to invoke."""
    app = FastAPI()
    app.include_router(ink_review.router)
    db = Mock()
    db.scalar.return_value = None
    app.dependency_overrides[database] = lambda: db
    owner = SimpleNamespace(id=str(uuid4()))
    monkeypatch.delenv("ALAN_USAGE_FILE", raising=False)
    monkeypatch.setenv("ALAN_VISION_URL", "https://vision.invalid/v1/chat/completions")
    monkeypatch.setenv("ALAN_VISION_MODEL", "test-vision")
    monkeypatch.setenv("ALAN_VISION_KEY", uuid4().hex)
    post = Mock()
    post.return_value.json.return_value = {"choices": [
        {"finish_reason": "stop", "message": {"content": json.dumps({"rows": ROWS})}}]}
    monkeypatch.setattr(ink_review.httpx, "post", post)
    buf = io.BytesIO()
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text("private", "synthetic metadata")
    Image.new("RGBA", (40, 24), "white").save(buf, "PNG", pnginfo=metadata)
    image = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    with TestClient(app) as client:
        assert client.get(PATH).status_code == 401
        assert client.post(PATH, json={"image": image}).status_code == 401
        post.assert_not_called()
        app.dependency_overrides[current] = lambda: owner
        yield client, post, image


def test_manual_review_never_uses_provider(api, monkeypatch):
    client, post, image = api
    monkeypatch.delenv("ALAN_VISION_URL")
    assert client.get(PATH).status_code == 503
    assert client.post(PATH, json={"transcript": SAMPLE}).json() == review_transcript(SAMPLE)
    assert client.post(PATH, json={"transcript": "", "image": image}).json()["status"] == "uncertain"
    assert client.post(PATH, json={"transcript": None, "image": image}).status_code == 422
    assert client.post(PATH, json={"transcript": "x=2\n"*33}).status_code == 422
    assert client.post(PATH, json={"image": image}).status_code == 503
    post.assert_not_called()


def test_owner_or_input_failure_happens_before_recognition(api):
    client, post, image = api
    for body in ({"image": image}, {"transcript": SAMPLE}):
        assert client.post(PATH, json={"asset": str(uuid4()), **body}).status_code == 404
    for body in ({}, {"image": "https://external.invalid/not-an-image"}, {"image": image, "history": "x"}):
        assert client.post(PATH, json=body).status_code == 422
    post.assert_not_called()


def test_vision_sends_only_sanitized_crop_and_uses_local_verification(api):
    client, post, image = api
    assert client.get(PATH).json() == {"local": False, "model": "test-vision"}
    result = client.post(PATH, json={"image": image, "page": 12345}).json()
    assert result["source"] == "vision" and result["model"] == "test-vision"
    assert labels(result) == [(2, "transpose"), (3, "extra_roots")]
    assert result["rows"] == ROWS
    assert post.call_count == 1 and not post.call_args.kwargs["follow_redirects"]
    payload = post.call_args.kwargs["json"]
    assert "thinking" not in payload and "12345" not in json.dumps(payload)
    content = payload["messages"][1]["content"]
    sent = content[0]["image_url"]["url"]
    assert sent != image and "synthetic metadata" not in str(base64.b64decode(sent.split(",")[1]))


def test_deepseek_flash_json_mode_is_scoped_to_provider(api, monkeypatch):
    client, post, image = api
    monkeypatch.setenv("ALAN_VISION_URL", "https://api.deepseek.com/v1/chat/completions")
    monkeypatch.setenv("ALAN_VISION_MODEL", "deepseek-flash")
    assert client.post(PATH, json={"image": image}).status_code == 200
    payload = post.call_args.kwargs["json"]
    assert payload["thinking"] == {"type": "disabled"}
    assert payload["response_format"] == {"type": "json_object"}


def test_model_cannot_supply_its_own_judgments_or_unfinished_output(api, monkeypatch):
    client, post, image = api
    monkeypatch.setenv("ALAN_VISION_URL", "http://127.0.0.1:18086/v1/chat/completions")
    assert client.get(PATH).json()["local"]
    response = post.return_value.json.return_value["choices"][0]
    for text in (json.dumps({"rows": ROWS, "uncertain": True}),
                 json.dumps({"rows": ROWS, "status": "uncertain"}),
                 json.dumps({"rows": [dict(ROWS[0], confidence="low"), *ROWS[1:]]}),
                 '{"issues":[{"line":1}],"status":"issues"}', 'please solve this problem'):
        response["message"]["content"] = text
        result = client.post(PATH, json={"image": image}).json()
        assert result["status"] == "uncertain" and result["issues"] == []
    response["message"]["content"] = SAMPLE
    assert labels(client.post(PATH, json={"image": image}).json()) == [(2, "transpose"), (3, "extra_roots")]
    response["finish_reason"] = "length"
    assert client.post(PATH, json={"image": image}).status_code == 502
