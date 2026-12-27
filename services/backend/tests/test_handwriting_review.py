"""Synthetic visual companion regressions with a rollback-only PostgreSQL fixture."""
import base64
from datetime import datetime, timedelta, timezone
import io
import json
from unittest.mock import Mock
from uuid import uuid4

from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image, PngImagePlugin
import pytest
from sqlalchemy.orm import Session

from learning import visual_study
from learning.auth import digest
from learning.db import Asset, Session as Login, User, database, engine
from learning.equation_check import corrected_steps, grade_attempt, linear_steps
from learning.main import app


@pytest.mark.parametrize("answer", [
    "2x=3", "-x=3", "y+x=3", "x=3，x=4", "x=3/2", "x=3.7", "x=3+2",
    "y=3", "x=3，尚未确定", "x=3\n我的最终答案：x=3",
])
def test_grade_never_matches_an_expression_suffix(answer):
    submission = "理由：之前猜 x=3\n我的最终答案：" + answer
    assert grade_attempt("解方程：2x=6", submission)[0] == "待核对"


def test_grade_accepts_only_explicit_solution():
    assert grade_attempt("解方程：2x=6", "理由：估计 x=2\n我的最终答案：x＝3")[0] == "数值通过"
    assert grade_attempt("2x=6", "答案：$x = 4$。")[0] == "需再练"
    assert grade_attempt("2x=-6", "x＝−3")[0] == "数值通过"
    assert grade_attempt("2x=3", "x=1.5")[0] == "待核对"
    assert not linear_steps("2x = 1 2\nx = 6")


def fix(before, after):
    return {"kind": "公式识别", "original": before, "revision": after}


TRANSCRIPT = "【识读】2x=6\nx=3【反馈】原始识读"


def test_apply_latest_correction_of_each_original_line_at_once():
    edits = [fix("原稿 2 x = 6", "更新为 2x=8"), fix("x=3", "x=4"), fix("2x=6", "2x=10")]
    answer, checked = corrected_steps(TRANSCRIPT, edits, "完整讲解")
    assert checked and "各行方程的解一致" in answer
    assert "2x=8" in answer and "x=4" in answer and "2x=10" not in answer
    assert "2x=6" in answer and "x=3" in answer


def test_no_chained_replacements_or_ambiguous_matches():
    response, used = corrected_steps(TRANSCRIPT, [fix("x=3", "x=4"), fix("x=4", "x=5")], "检查思路")
    assert used and "x=4" in response and "x=5" not in response
    repeated = TRANSCRIPT.replace("x=3", "x=3\nx=3")
    assert corrected_steps(repeated, [fix("x=3", "x=4")], "检查思路") == (repeated, False)
    edits = [fix("负x=3", "x=5"), fix("x=3", "x=4/2"), fix("x=3", "x=4"), fix("y+x=3", "x=4")]
    assert corrected_steps(TRANSCRIPT, edits, "检查思路") == (TRANSCRIPT, False)


@pytest.fixture
def crop():
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text("private", "hidden annotation")
    stream = io.BytesIO()
    Image.new("RGBA", (40, 40), (90, 10, 70, 0)).save(stream, "PNG", pnginfo=metadata)
    return "data:image/png;base64," + base64.b64encode(stream.getvalue()).decode()


def test_crop_removes_unseen_pixels_and_metadata(crop):
    cleaned = visual_study.crop_data(crop)
    with Image.open(io.BytesIO(base64.b64decode(cleaned.split(",", 1)[1]))) as image:
        assert image.getpixel((0, 0)) == (255, 255, 255)
        assert "private" not in image.info


@pytest.fixture
def vision(monkeypatch):
    monkeypatch.setenv("ALAN_VISION_MODEL", "sample")
    monkeypatch.setenv("ALAN_VISION_KEY", uuid4().hex)
    monkeypatch.setenv("ALAN_VISION_URL", "https://vision.invalid/v1/chat/completions")
    monkeypatch.delenv("ALAN_USAGE_FILE", raising=False)
    post = Mock()
    post.return_value.json.return_value = {
        "choices": [{"message": {"content": TRANSCRIPT}, "finish_reason": "stop"}],
    }
    monkeypatch.setattr(visual_study.httpx, "post", post)
    return post


def test_vision_disallows_plaintext_remote_and_url_credentials(monkeypatch, vision):
    for endpoint in ("http://vision.invalid/", "http://127.0.0.1:8080@vision.invalid/",
                     "https://a@vision.invalid/", "https://", "https://vision.invalid:invalid"):
        monkeypatch.setenv("ALAN_VISION_URL", endpoint)
        with pytest.raises(HTTPException) as exc:
            visual_study.provider()
        assert exc.value.status_code == 503
    vision.assert_not_called()


@pytest.fixture
def ink_api(monkeypatch):
    """Use real bearer authentication and nest all commits inside a rollback-only test."""
    if (engine.url.host, engine.url.port) != ("127.0.0.1", 55437):
        pytest.skip("Use the isolated local PostgreSQL instance")
    with engine.connect() as connection:
        tx = connection.begin()
        try:
            with Session(bind=connection, join_transaction_mode="create_savepoint") as db:
                alice, bob = str(uuid4()), str(uuid4())
                asset = str(uuid4())
                tokens = []
                for owner in (alice, bob):
                    token = uuid4().hex
                    db.add(User(id=owner, name=owner, password_hash="no-login"))
                    db.flush()
                    db.add(Login(owner=owner, digest=digest(token),
                                 expires=datetime.now(timezone.utc) + timedelta(minutes=5)))
                    tokens.append({"Authorization": "Bearer " + token})
                db.add(Asset(id=asset, owner=alice, name="sample.pdf", size=100))
                db.commit()
                monkeypatch.setitem(app.dependency_overrides, database, lambda: db)
                with TestClient(app, headers={"X-Learning-Client": "1"}) as client:
                    yield client, asset, *tokens
        finally:
            tx.rollback()


def test_checkpoint_preserves_new_and_legacy_strokes(ink_api, crop):
    client, asset, alice, bob = ink_api
    path = "/api/workspace/checkpoints/" + str(uuid4())
    old = {"tool": "pen", "points": [[0, 0], [0.6, 1]]}
    new = dict(old, id=str(uuid4()), width=0.006, color="#aA15B2")
    data = dict(revision=0, page=1, asset=asset, image=crop, level="指出疑点",
                strokes=[old, new, dict(old, width=None, id=None, color=None)], events=[], turns=[])
    assert client.put(path, json=data, headers=bob).status_code == 404
    for invalid in ({"color": "red"}, {"id": "x"}, {"width": 0}, {"width": 0.11}, {"width": "0.01"}):
        body = dict(data, strokes=[{**new, **invalid}])
        assert client.put(path, json=body, headers=alice).status_code == 422
    assert client.put(path, json=data, headers=alice).json()["revision"] == 1
    assert client.put(path, json=data, headers=alice).status_code == 409
    assert client.get(path, headers=bob).status_code == 404
    assert client.get(path, headers=alice).json()["strokes"] == [old, new, old]


@pytest.mark.parametrize("local", [True, False])
def test_corrections_remain_on_backend_across_followups(ink_api, vision, crop, local, monkeypatch):
    if local:
        monkeypatch.setenv("ALAN_VISION_URL", "http://127.0.0.1:18086/v1/chat/completions")
    client, asset, alice, bob = ink_api
    path = f"/api/workspace/materials/{asset}/visual-question"
    edits = f"/api/workspace/corrections/page/{asset}/1"
    body = dict(page=1, image=crop, question="检查等式", level="完整讲解")
    assert client.get("/api/workspace/vision", headers=alice).json() == dict(model="sample", local=local)
    assert client.post(path, json=body).status_code == 401
    assert client.post(path, json=body, headers=bob).status_code == 404
    vision.assert_not_called()
    unrelated = fix("本页个人笔记", "与选区无关的私人信息")
    assert client.post(edits, json=unrelated, headers=alice).status_code == 200
    original = client.post(path, json=body, headers=alice).json()
    assert original["checked"] and not original["used_corrections"]
    for change in (fix("2x=6", "2x=8"), fix("x=3", "x=4")):
        assert client.post(edits, json=change, headers=alice).status_code == 200
    reviewed = client.post(path, json=body, headers=alice).json()
    assert reviewed["used_corrections"] and reviewed["checked"]
    assert "各行方程的解一致" in reviewed["answer"]
    followup = dict(body, previous="上次提问：检查等式\n答复：" + reviewed["answer"])
    assert client.post(path, json=followup, headers=alice).status_code == 200
    variant = dict(body, purpose="variant", previous="按订正稿复核\n$2x=7$")
    assert client.post(path, json=variant, headers=alice).status_code == 200
    assert vision.call_count == 4
    for call in vision.call_args_list:
        assert call.kwargs["follow_redirects"] is False
        text = call.kwargs["json"]["messages"][1]["content"][1]["text"]
        assert text == body["question"]


def test_local_arithmetic_sends_nothing_to_model(ink_api, vision, crop):
    client, asset, alice, _ = ink_api
    body = dict(page=1, image=crop, previous="解方程：2x=6", question="2x=3", purpose="attempt", level="检查思路")
    path = f"/api/workspace/materials/{asset}/visual-question"
    result = client.post(path, json=body, headers=alice).json()
    assert result["verdict"] == "待核对" and not result["checked"]
    assert client.post(path, json=dict(body, question="x=3"), headers=alice).json()["checked"]
    vision.assert_not_called()


def test_usage_log_accepts_only_counters(tmp_path, monkeypatch):
    path = tmp_path / "usage.jsonl"
    monkeypatch.setenv("ALAN_USAGE_FILE", str(path))
    visual_study.measure("sample", "vision", {"prompt_tokens": "private", "completion_tokens": 7}, 1)
    record = json.loads(path.read_text("utf-8"))
    assert record["input"] is None and record["output"] == 7
    assert visual_study.token_counts({"completion_tokens_details": {"reasoning_tokens": "private"}})["reasoning"] is None
