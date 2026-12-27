"""Text-only teaching boundary. HTTP doubles use synthetic course evidence only."""

import json
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from learning import ink_solve as api, ink_teacher as teacher
from learning.auth import current
from learning.db import database

ROOT = "/api/workspace/ink-solve"
QUESTION = {"transcript": "2x+3=11\n2x=14"}
CALCULUS = {"transcript": "求导：x^2*sin(x)\ny'=2*x*cos(x)"}


def reply(refs):
    return {
        "steps": [
            {"heading": "识别因子", "label": "分别求导。", "citations": refs},
            {"heading": "相加", "formula": r"2x\sin x+x^2\cos x", "label": "两项都需要保留。"},
        ],
        "focus_line": 3,
    }


@pytest.fixture
def session(monkeypatch):
    owner = SimpleNamespace(id=str(uuid4()))
    db = SimpleNamespace(commit=Mock())
    app = FastAPI()
    app.include_router(api.router)
    app.dependency_overrides[current] = lambda: owner
    app.dependency_overrides[database] = lambda: db
    course = {"id": str(uuid4()), "name": "微积分"}
    sources = [
        {
            "kind": "book",
            "title": "不要发送的文件名",
            "asset": str(uuid4()),
            "page": 3,
            "quote": "乘积法则的基本原理，求导时保留另一个因子。",
        }
    ]
    progress = ["你在本课标记过疑问。"]
    clips = [
        {
            "kind": "recording",
            "recording": str(uuid4()),
            "title": "录音标题",
            "start_ms": 150,
            "end_ms": 1234,
            "quote": "保留另一项。",
        }
    ]
    data = SimpleNamespace(
        owner=owner,
        sources=sources,
        clips=clips,
        progress=progress,
        course=course,
        response={
            "steps": [
                {"content": "识别两个函数。", "citations": [{"id": "S1", "quote": "保留另一个因子"}]},
                {"content": "保留另一个因子。"},
                {"content": "检查是否漏项。"},
            ]
        },
        sent=[],
    )

    def send(url, **options):
        assert db.commit.called and not options["follow_redirects"]
        data.sent.append(options["json"])
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": json.dumps(data.response)}, "finish_reason": "stop"}]},
        )

    monkeypatch.setattr(api.study_progress, "restricted", lambda *_: False)
    monkeypatch.setattr(api.ink_materials, "resolve_course", lambda *_: data.course)
    monkeypatch.setattr(api.ink_materials, "loose_books", lambda *_: [])
    monkeypatch.setattr(api.ink_materials, "course_options", lambda *_: [course])
    monkeypatch.setattr(api.ink_materials, "material_sources", lambda *_: sources)
    monkeypatch.setattr(api.ink_progress, "lesson_context", lambda *_: {"progress": progress, "sources": clips})
    monkeypatch.setattr(
        api, "provider", lambda: (httpx.URL("https://api.deepseek.com/"), "deepseek-flash", "stub")
    )
    monkeypatch.setattr(teacher.httpx, "post", send)
    monkeypatch.setattr(teacher, "measure", lambda *_: None)
    with TestClient(app) as client:
        data.post = lambda body: client.post(ROOT, json=body)
        data.preview = lambda body=QUESTION: client.post(ROOT + "/preview", json=body)
        yield data


def test_typed_question_to_explanation(session):
    response = session.preview(CALCULUS)
    assert response.headers["cache-control"] == "no-store"
    view = response.json()
    assert not session.sent and view["review"]["status"] == "issues"
    assert "乘积法则" in view["terms"]
    assert [s["id"] for s in view["sources"]] == ["S1", "S2"]
    assert session.post(dict(CALCULUS, token=view["token"], allow_general=True)).status_code == 409
    assert not session.sent
    res = session.post(dict(CALCULUS, token=view["token"]))
    assert res.headers["cache-control"] == "no-store"
    value = res.json()
    assert value["mode"] == "grounded" and value["focus_line"] == 2
    assert value["steps"][0]["refs"] == ["S1"] and value["steps"][-1]["emphasis"]
    (payload,) = session.sent
    assert "tools" not in payload
    raw = payload["messages"][-1]["content"]
    data = json.loads(raw)
    assert data["本地验算"]["需复核行"] == [2]
    assert data["学习进度"] == session.progress and data["课程"] == "微积分"
    assert data["原文"] == [
        dict(id="S1", kind="book", quote=session.sources[0]["quote"]),
        dict(id="S2", kind="recording", quote=session.clips[0]["quote"]),
    ]
    assert session.owner.id not in raw and session.course["id"] not in raw


@pytest.mark.parametrize(
    "change",
    ["owner", "transcript", "keyword", "page", "course", "quote", "progress", "recording", "provider", "exam"],
)
def test_recheck_before_sending(session, change, monkeypatch):
    body = dict(QUESTION, token=session.preview().json()["token"])
    if change == "owner":
        session.owner.id = str(uuid4())
    elif change in ("transcript", "keyword"):
        body[change] = "欧姆定律"
    elif change == "page":
        session.sources[0]["page"] += 1
    elif change == "course":
        session.course["id"] = str(uuid4())
    elif change == "quote":
        session.sources[0]["quote"] = "这是新版本的文字。"
    elif change == "progress":
        session.progress.clear()
    elif change == "recording":
        session.clips.clear()
    elif change == "provider":
        monkeypatch.setattr(api, "provider", lambda: (httpx.URL("http://127.0.0.1/"), "other", "stub"))
    else:
        monkeypatch.setattr(api.study_progress, "restricted", lambda *_: True)
        assert session.preview().status_code == 409
    assert session.post(body).status_code == 409
    assert not session.sent


def test_no_evidence_requires_opt_in_even_with_progress(session):
    session.sources.clear()
    session.clips.clear()
    question = {"transcript": "什么是机会成本？"}
    view = session.preview(question).json()
    assert "机会成本" in view["terms"] and view["progress"] and not view["sources"]
    body = dict(question, token=view["token"])
    assert session.post(body).status_code == 409 and not session.sent
    session.response = reply([])
    result = session.post(dict(body, allow_general=True)).json()
    assert result["mode"] == "general" and result["focus_line"] is None
    data = json.loads(session.sent[0]["messages"][-1]["content"])
    assert set(data) == {"逐行转录", "知识点", "本地验算"}
    assert data["本地验算"] is None


@pytest.mark.parametrize("bad", ["missing", "unknown", "mismatch", "url", "tex", "page", "refusal"])
def test_discard_unverifiable_answer(session, bad):
    session.response = reply([{"id": "S1", "quote": "保留另一个因子"}])
    step = session.response["steps"][0]
    if bad == "missing":
        step["citations"] = []
    elif bad in ("unknown", "mismatch"):
        step["citations"][0]["id"] = "S8" if bad == "unknown" else "S2"
    elif bad == "refusal":
        session.response["steps"] = []
    else:
        step["label"] = {"url": "https://example.org/", "tex": r"\href{abc}{abc}", "page": "教材第 56 页"}[bad]
    question = {"transcript": "请解释乘积法则"}
    view = session.preview(question).json()
    value = session.post(dict(question, token=view["token"])).json()
    assert value["mode"] == "insufficient" and not value["steps"] and not value["focus_line"]


def test_model_error_and_unconfigured_model(session, monkeypatch):
    session.response = {"private": "untrusted response"}
    value = session.post(dict(QUESTION, token=session.preview().json()["token"]))
    assert value.status_code == 502 and "untrusted" not in value.text
    monkeypatch.setattr(api, "provider", Mock(side_effect=HTTPException(503, "internal")))
    view = session.preview().json()
    assert view["provider"] is None and view["sources"]
    value = session.post(dict(QUESTION, token=view["token"]))
    assert value.status_code == 503 and "internal" not in value.text and len(session.sent) == 1


def test_input_boundaries_and_manual_search(session):
    for extra in (
        {"image": "a"},
        {"sources": []},
        {"transcript": " "},
        {"transcript": "\u001c"},
        {"transcript": "y" * 161},
        {"progress": ["a"]},
        {"page": 0},
        {"keyword": "b" * 81},
    ):
        assert session.preview({**QUESTION, **extra}).status_code == 422
    assert session.post(QUESTION).status_code == 422 and not session.sent
    view = session.preview({"transcript": "说明欧姆定律", "keyword": "串联、分压，分压"}).json()
    assert view["terms"] == ["串联", "分压"]
    assert "欧姆定律" in session.preview({"transcript": "根据欧姆定律求电流"}).json()["terms"]


def test_model_cannot_change_verified_formula(session):
    view = session.preview().json()
    submitted = dict(QUESTION, token=view["token"])
    data = session.post(submitted).json()
    assert data["mode"] == "grounded"
    assert [s["formula"] for s in data["steps"] if s.get("emphasis")] == [r"x=\frac{8}{2}=4"]
    session.response["steps"][-1]["formula"] = "x=7"
    res = session.post(submitted)
    assert res.status_code == 502 and "x=7" not in res.text
    session.response["steps"][-1] = {"content": "最终答案是 x=7"}
    assert session.post(submitted).json()["mode"] == "insufficient"


@pytest.mark.parametrize("change", ["exam", "withdrawn"])
def test_context_revoked_during_generation(session, monkeypatch, change):
    def generate(*_):
        if change == "withdrawn":
            session.sources.clear()
        else:
            monkeypatch.setattr(api.study_progress, "restricted", lambda *_: True)
        return {"notice": "outdated-answer"}

    view = session.preview().json()
    monkeypatch.setattr(teacher, "explain", generate)
    response = session.post(dict(QUESTION, token=view["token"]))
    assert response.status_code == 409 and "outdated-answer" not in response.text
