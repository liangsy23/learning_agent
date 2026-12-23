"""Synthetic curriculum contract. No production user, IDE or model required."""
from io import BytesIO

import pytest
from pypdf import PdfReader

from productivity_fixture import build_course, history, require_lab, transcript


def test_second_book_has_complete_example_and_separate_print_numbers():
    sources = build_course()
    book = PdfReader(BytesIO(sources["supplement"][1]))
    pages = [page.extract_text() for page in book.pages]
    assert len(pages) >= 158
    assert "印页 143" in pages[154] and "例题" in pages[154]
    assert "续例" in pages[155]
    assert 0 < pages[156].index("例题结束") < pages[156].index("推导")
    assert not pages[151].strip() and book.pages[151].images
    slides = PdfReader(BytesIO(sources["slides"][1]))
    assert [i for i, p in enumerate(slides.pages, 1)
            if "校准参考面" in p.extract_text()] == [41]
    assert slides.pages[40].extract_text().index("校准参考面") > 1800


def test_teacher_boundary_and_three_histories():
    before, after = transcript(), transcript(correction=True)
    assert before[59]["start_ms"] < 60000 <= before[60]["end_ms"]
    assert before[:60] == after[:60]
    assert before[60]["speaker"] == "student"
    assert after[-1]["text"].startswith("更正")
    assert [len(history(key)) for key in ("independent", "helped", "empty")] == [2, 1, 0]
    assert history("helped")[0]["reflection"]["kind"] == "hint"
    assert len({item["role"] for item in history("independent")}) == 2


def test_demo_refuses_to_write_without_positive_lab_guard(monkeypatch):
    monkeypatch.delenv("ALAN_PRODUCTIVITY_DEMO", raising=False)
    with pytest.raises(RuntimeError):
        require_lab()
