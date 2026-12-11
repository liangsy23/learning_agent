import pytest

from learning.agent_memory import requests_profile_change, requests_saved_profile
from learning.assistant_api import MemoryProfile, compose_memory_markdown, parse_memory_markdown
from learning.profile_edits import Edits, apply_patches


def test_profile_round_trip_preserves_each_setting():
    saved = MemoryProfile(style="公式沿用讲义符号。\n结尾用自命名对照卡。", rhythm="每次二十五分钟。", notes="准备通信竞赛。")
    fields = saved.model_dump()
    assert parse_memory_markdown(compose_memory_markdown(saved)) == fields
    edits = Edits(edits=[{"field":"style", "before":"结尾用自命名对照卡。", "after":""}])
    assert parse_memory_markdown(apply_patches(fields, edits)) == {**fields, "style":"公式沿用讲义符号。"}


def test_profile_edits_use_only_exact_unique_text():
    fields = {"style":"先做一题。先做一题。","rhythm":"","notes":""}
    with pytest.raises(ValueError):
        apply_patches(fields, Edits(edits=[{"field":"style","before":"先做一题。","after":""}]))
    with pytest.raises(ValueError):
        apply_patches(fields, Edits(edits=[{"field":"notes","before":"不存在","after":""}]))


def test_profile_questions_and_exceptions_do_not_edit_long_term_settings():
    assert requests_profile_change("请将我的长期目标改为期末及格。")
    assert requests_profile_change("请删除我的讲解偏好中的卡片规则。")
    for text in ("如何删除个人学习偏好？","我保存的长期目标是什么？","仅今天把学习偏好改为口头复述。","如果改为竞赛，我的长期目标会怎样？"):
        assert not requests_profile_change(text)
    assert requests_saved_profile("按我保存的常规偏好安排。")
    assert requests_saved_profile("请帮我推荐今晚自习收尾时做的一件事。")
    assert not requests_saved_profile("昨天做错的是哪道电路题？")
