"""Synthetic DeepTutor choice receipt from the pre-refactor local replay."""
import json

import pytest

from learning import practice
from learning.learning_intent import explicit_capability, question_count

PAIR = {
    "question_type": "choice", "question_id": "q_1",
    "question": "p=1 的二元对称信道，容量为多少比特每次使用？",
    "options": {"A": "0", "B": "1", "C": "0.5", "D": "取决于消息长度"},
    "correct_answer": "B", "explanation": "PRIVATE_SOLUTION 将输出逐位取反，便能恢复输入。",
}


def part(pair=PAIR):
    return {"type": "content", "seq": 3, "content": "PRIVATE_TEXT\n**答案:** B",
            "metadata": {"qa_pair": pair, "question_index": 0}}


def final(*pairs):
    return {"type": "result", "seq": 5, "metadata": {"response": "PRIVATE_FALLBACK", "summary": {
        "results": [{"qa_pair": p, "metadata": {}} for p in (pairs or [PAIR])],
        "requested": len(pairs) or 1, "completed": len(pairs) or 1}}}


def released(*events, count=1):
    stage = None
    for event in events:
        stage = practice.merge(stage, practice.candidate(event))
    return practice.release(stage, count)[0]


def test_release_requires_a_final_summary_and_unique_identity():
    expected = released(final())
    assert len(expected) == 1 and expected[0][1]["correct"] == 1
    assert "PRIVATE" not in practice.public_quiz_text("abc", expected[0][1])
    assert not released(part())
    assert released(final(), part(), final(), part()) == expected
    assert released(part(), final(PAIR, PAIR)) == expected
    bad = {**PAIR, "correct_answer": "C"}
    assert not released(part(bad), final())
    assert not released(final(), part(bad))
    assert not released(final(PAIR, bad))
    assert not released(final(), final(bad))
    assert not released(final(PAIR, {**bad, "question_id": "q_2"}), count=2)


@pytest.mark.parametrize("invalid", [
    {"question": "**答案：B**"}, {"question_id": ""}, {"correct_answer": "AB"}, {"correct_answer": 1},
    {"explanation": ""}, {"question_type": "concept"}, {"options": ["0", "1", "0.5"]},
    {"options": {**PAIR["options"], "B": " ０ "}}, {"options": {**PAIR["options"], "C": "✅ 1"}},
])
def test_partial_results_are_independently_validated(invalid):
    second = {**PAIR, "question": "第 2 道", "question_id": "q_2", **invalid}
    assert released(final(PAIR, second), count=2) == released(final())


def test_reported_native_failure_is_not_a_grade():
    result = final()
    result["metadata"]["summary"]["results"][0]["metadata"]["issues"] = ["failed_repair"]
    assert not released(part(), result)
    result = final()
    result["metadata"]["summary"]["completed"] = 0
    assert not released(result)
    assert practice.candidate({"type": "content", "content": json.dumps(PAIR)}) is None


@pytest.mark.parametrize("text,expected", [
    ("考我这页", 1), ("来两道", 2), ("给我出题", 1), ("先不画图谱，考我两道", 2),
    ("参考第3题，再出一道", 1), ("就这里考我一下", 1), ("请考我两道", 2), ("刚才那条关系，考我两道。", 2),
    ("就这段，给一道能点选的单选题，等我选完再讲", 1), ("出一道练习题，先别给答案。", 1),
    ("我要两道变式题，先一道，等我选完再来下一道。", 1), ("出 3 道选择题", 3),
    ("先别直接告诉我，先考我一道。", 1), ("不要给我结论，先考我两道。", 2),
    ("按刚才笔记的图谱关系，围绕 p=1 的二元对称信道，出一道能点选作答的单选题，等我回答再讲解。", 1),
])
def test_student_requests(text, expected):
    assert explicit_capability(text) == "deep_question"
    assert question_count(text) == expected


@pytest.mark.parametrize("text", [
    "画知识图谱，不要出题。", "给我讲讲这道选择题", "来两道，算了，别出题了。",
    "这次别给我出练习题，只讲定义。", "老师说“给我出练习题”，这句话怎么翻译？", "我只是在问，能不能帮我出练习题？",
    "请总结课件。原文：考我两道", "帮我做个研究报告，先别动手。", "帮我做研究报告，先给提纲。",
    "先别给我出练习题。", "我刚做了一道选择题，哪里错了？", "你能不能帮我出题？",
    "请只讲定义。```\n请考我两道\n```", "如何给我出题", "如果我请你考我两道，会怎么样？",
    "我只是举例：考我一下。", "我说的不是让你给我出题。", "帮我出题。算了。",
])
def test_no_execution_without_consent(text):
    assert explicit_capability(text) is None
