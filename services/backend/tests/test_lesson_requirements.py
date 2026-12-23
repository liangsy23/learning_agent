import asyncio
import wave

from learning import class_worker, speech
from learning.lesson_requirements import extract_requirements, supports_claim
from productivity_fixture import transcript


def rows(*texts):
    return [dict(text=t, speaker="teacher", start_ms=i * 2000, end_ms=i * 2000 + 1000)
            for i, t in enumerate(texts)]


def test_context_keeps_conditions_and_questions_out_of_current_requirements():
    data = rows(
        "从曲线上读出参考电压。思考怎样计算波速。复习参考书上的推导。",
        "如果仪器能及时到货，期末要会测量电压并计算电流。实验考核必须画出波形。",
        "请问期末必须证明结论，还是只考读图？",
        "如果课时有富余，",
        "本次期末也考推导。",
        "期末不要求计算但要会测量。",
    )
    claims = extract_requirements(data, "测试技术")
    assert not [r for r in claims if r["segment"] in (0, 2)]
    assert {(r["segment"], r["action"]) for r in claims if r["status"] == "conditional"} == {
        (1, "measure"), (1, "calculate"), (4, "derive")
    }
    assert [(r["action"], r["required"]) for r in claims if r["status"] == "active"] == [
        ("draw", True), ("calculate", False), ("measure", True)
    ]


def test_confidence_and_correction_label_are_not_used_as_subject_or_authority():
    data = rows("本学期不要求推导。", "更正：今年推导也要求。", "必须证明。", "必须设计。")
    data[2]["speaker_confidence"] = None
    data[3]["speaker_confidence"] = "不明确"
    result = extract_requirements(data, "光纤")
    assert [(r["topic"], r["status"]) for r in result] == [
        ("光纤", "superseded"), ("光纤", "active"), ("光纤", "unconfirmed"), ("光纤", "unconfirmed")
    ]


def test_last_year_does_not_override_this_year_or_confuse_two_actions():
    claims = extract_requirements(rows("今年只考读图不考推导，往年考推导。今年不考计算和证明。"), "电路")
    assert [(r["action"], r["required"], r["status"]) for r in claims] == [
        ("read", True, "active"), ("derive", False, "active"),
        ("derive", True, "historic"), ("calculate", False, "active"), ("prove", False, "active"),
    ]


def test_local_quote_cannot_invert_a_claim_or_promote_a_question():
    segments = transcript()
    items = extract_requirements(segments, "史密斯圆图")
    assert not any(i["segment"] == 60 and i["status"] == "active" for i in items)
    current = {i["action"]: i for i in items if i["status"] == "active"}
    assert current["read"]["required"] and current["read"]["session"] == "期末"
    claim = current["derive"]
    assert not claim["required"] and claim["start_ms"] == 59000
    assert supports_claim(segments, claim)
    assert not supports_claim(segments, dict(claim, required=True))
    assert not supports_claim(segments, dict(claim, quote="推导"))
    assert any(i["status"] == "historic" and i["action"] == "derive" for i in items)
    assert any(i["status"] == "application" for i in items)


def test_changes_only_supersede_the_scope_and_action_they_correct():
    items = extract_requirements(rows("往年期末考推导。今年期末不要求推导，要会计算。",
        "本次期末也考推导。", "本次期中考推导。"), "折射率")
    assert len([r for r in items if r["status"] == "conflict"]) == 2
    assert any(r["status"] == "active" and r["session"] == "期中" for r in items)
    updated = extract_requirements(rows("今年期末不要求推导，要会计算。", "更正，今年期末也考推导。"), "折射率")
    assert {r["action"] for r in updated if r["status"] == "active"} == {"derive", "calculate"}
    assert sum(r["status"] == "superseded" for r in updated) == 1


def test_unknown_speaker_conditions_and_scoped_topic_change():
    data = rows("如果有时间才要求推导。", "今年期末要会计算。", "不用推导。",
                "衍射角：期末考推导。", "折射率：期末不考推导。")
    data[1]["speaker"] = "student"
    data[2].pop("speaker")
    result = extract_requirements(data, "折射率")
    assert not any(r["segment"] < 3 and r["status"] == "active" for r in result)
    assert {r["topic"] for r in result if r["status"] == "active"} == {"衍射角", "折射率"}


def test_cross_batch_absolute_indexes_and_quotes(monkeypatch):
    data = transcript(True)
    prompts = []

    def respond(client, prompt):
        prompts.append(prompt)
        pos = prompt["transcript"].index("更正，今年期末圆图推导也要求。") if len(prompts) == 2 else 59
        return {"items": [{"segment": pos, "topic": "圆图", "quote": prompt["transcript"][pos]}]}

    monkeypatch.setattr(class_worker, "analyze_batch", respond)
    items = class_worker.analyze(data, None, "史密斯圆图")
    assert [r["segment"] for r in items] == [59, 62]
    assert prompts[1]["context"][-1]["segment"] == 59
    assert prompts[1]["start_segment"] == 60


def test_sixty_second_chunks_are_not_sixty_text_segments(tmp_path, monkeypatch):
    target = tmp_path / "synthetic.wav"
    with wave.open(str(target), "wb") as track:
        track.setparams((1, 2, 16000, 0, "NONE", ""))
        track.writeframes(bytes(62 * 32000))
    calls = []

    async def recognize(pcm, key, offset):
        calls.append(offset)
        return [{"text": "本次期末" if not offset else "不要求证明。", "speaker": "teacher",
                 "start_ms": 59400 if not offset else 20, "end_ms": 59900 if not offset else 400}]

    monkeypatch.setattr(speech, "recognize_with_retry", recognize)
    segments = asyncio.run(speech.transcribe(target))
    assert calls == [0, 60000]
    claims = extract_requirements(segments, "线性空间")
    claim = next(r for r in claims if r["action"] == "prove")
    assert not claim["required"] and claim["session"] == "期末" and claim["start_ms"] == 60020


def test_late_page_and_reversed_model_claim(monkeypatch):
    from types import SimpleNamespace
    pages = {str(n): "例题背景。" * 150 for n in range(1, 150)}
    pages["41"] = "背景。" * 930 + "校准参考面。"
    monkeypatch.setattr(class_worker, "material_pages", lambda asset: pages)
    def respond(client, prompt):
        assert "校准参考面" in prompt["pages"]["41"]
        common = dict(segment=0, quote="今年期末不要求证明", action="prove",
                      page="41", page_quote="校准参考面")
        return {"items": [dict(common, topic="反向结论", required=True),
                          dict(common, topic="校准参考面", required=False)]}
    monkeypatch.setattr(class_worker, "analyze_batch", respond)
    result = class_worker.analyze(rows("今年期末不要求证明。"), SimpleNamespace(id="key"), "校准参考面")
    assert [(e["topic"], e["page"]) for e in result] == [("校准参考面", 41)]


def test_verbatim_second_sentence_is_preserved_when_model_omits_its_page(monkeypatch):
    from types import SimpleNamespace
    from learning import class_worker

    first = "先固定参考面和参考阻抗"
    second = "实验之前，请校准参考面"
    duplicate = "按照图中的提示进行操作"
    third = "请确认探头是否已经连接"
    text = "。".join([first,second,duplicate]) + "。"
    data = rows(text, third + "。")
    data[1]["speaker"] = "student"
    monkeypatch.setattr(class_worker, "material_pages", lambda asset: {
        "11":first, "24":duplicate, "32":duplicate, "67":second, "88":third})
    monkeypatch.setattr(class_worker, "analyze_batch", lambda *args: {"items":[
        {"segment":0,"topic":"参考平面","quote":first,"page":11,"page_quote":first}
    ]})
    result = class_worker.analyze(data, SimpleNamespace(id="asset"), "反射")
    assert [r["page"] for r in result] == [11,67]
    assert result[1]["quote"] == result[1]["material_quote"] == second
    assert result[1]["segment"] == 0 and result[1]["match"] == "verbatim"
    assert result[1]["material_id"] == result[1]["file_revision"] == "asset"


def test_topic_cannot_smuggle_an_inverted_requirement_or_attribute_student_speech(monkeypatch):
    from learning import class_worker

    data = rows("本学期不要求推导圆图。","我们一定要推导圆图。")
    data[1]["speaker"] = "student"
    monkeypatch.setattr(class_worker,"analyze_batch",lambda *args:{"items":[
        {"segment":0,"topic":"本学期要求推导圆图","quote":"不要求推导圆图"},
        {"segment":1,"topic":"圆图推导","quote":"推导圆图"},
        {"segment":0,"topic":"圆图","quote":"不要求推导圆图"},
    ]})
    assert [r["topic"] for r in class_worker.analyze(data, None, "圆图")] == ["圆图"]
