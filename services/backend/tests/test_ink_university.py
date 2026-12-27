"""Exercise the actual worker boundary and remapping to the original image."""

import pytest

from learning import ink_university as university
from learning.ink_review import review_transcript, review_vision


@pytest.mark.parametrize(
    ("problem", "answer", "topic"),
    [
        ("y=x^2 sin x", "y′=2x sin x + x^2 cos x", "求导"),
        (r"\lim_{x\to 0} \frac{\sin x}{x}", "1", "极限"),
        (r"∫ 2x dx", "F(x) = x² + C", "不定积分"),
        (r"\int_{0}^{12}x^{2}\,dx", "576", "定积分"),
        ("det [1，2；3，4]", "det(A) = −2", "行列式"),
        ("矩阵乘法：[1,2;3,4] × [2,0;1,2]", "AB=[4,4;10,8]", "矩阵乘法"),
        ("逆矩阵：[1,0;0,2]", r"A^{-1}=[1,0;0,\frac{1}{2}]", "逆矩阵"),
        ("求秩：[1,2;2,4]", "rank(A)=1", "秩"),
        ("方程组：[2,1,5;1,-1,1]", "[2,1]", "方程组"),
        ("行最简形：[1,2;2,4]", "[1,2;0,0]", "行最简形"),
        ("特征值：[2,1;1,2]", "λ=[1,3]", "特征值"),
    ],
)
def test_topic_aliases_and_complete_correct_review(problem, answer, topic):
    out = review_transcript(problem + "\n" + answer)
    assert out["status"] == "consistent", out["message"]
    assert out["topic"] == topic and not out["issues"]
    assert [row["text"] for row in out["rows"]] == [problem, answer]
    assert all(row["tex"] for row in out["rows"])
    assert any(step.get("emphasis") for step in out["steps"])


def test_duplicate_caption_preserves_box_and_line_even_for_repeated_function():
    rows = [
        {"text": t, "box": [0.2, y, 0.42, 0.17]}
        for y, t in zip([0.01, 0.30, 0.66], ["求导：x^2*sin(x)", "y = x^2 sin x", "y' = 2x cos x"])
    ]
    out = review_vision("fixture", rows)
    assert out["status"] == "issues"
    (issue,) = out["issues"]
    assert (issue["line"], issue["kind"]) == (3, "derivative")
    assert out["rows"][2]["box"] == rows[2]["box"]
    assert out["rows"][1]["text"] == rows[1]["text"]
    assert any("乘积" in step["heading"] for step in issue["steps"])
    rows[1]["text"] = "y = x^3 sin x"
    assert review_vision("fixture", rows)["status"] == "uncertain"


def test_vision_uncertainty_and_resource_limits_never_generate_error_marks(monkeypatch):
    rows = [{"text": "行列式：[1,2;3,4]"}, {"text": "=2", "uncertain": True}]
    calls = []

    def timed_out(*args, **kwargs):
        calls.append(kwargs)
        raise university.subprocess.TimeoutExpired("worker", kwargs["timeout"])

    monkeypatch.setenv("ALAN_VISION_KEY", "sentinel")
    monkeypatch.setattr(university.subprocess, "run", timed_out)
    assert review_vision("fixture", rows)["status"] == "uncertain"
    assert review_transcript("求导：x\n" + "2\n" * 11)["status"] == "uncertain"
    assert not calls
    out = review_transcript("求导：x\n2")
    assert out["status"] == "uncertain" and out["issues"] == []
    assert len(calls) == 1 and "ALAN_VISION_KEY" not in calls[0]["env"]


@pytest.mark.parametrize(
    "raw",
    [
        "求导：x^2\n2*x\n这一步无法识读",
        "求导：sin x^2\ncos(x)^2",
        "定积分：∫x dy\n3",
        "求导：x^2\n2*x\n秩：[1,2;2,1]",
        "极限：x->0,1/x\n0",
        "逆矩阵：[a,0;0,1]\n[1,0;0,1]",
    ],
)
def test_do_not_partially_grade_ambiguous_or_mixed_problems(raw):
    out = review_transcript(raw)
    assert out["status"] == "uncertain" and not out["issues"] and "steps" not in out


def test_multiplication_points_at_each_rows_own_mismatch():
    out = review_transcript("矩阵乘法：[1,2;3,4]*[2,0;1,2]\n[9,4;10,8]\n[4,4;10,0]")
    first, second = out["issues"]
    assert first["line"] == 2 and "第 1 行第 1 列" in first["hint"]
    assert second["line"] == 3 and "第 2 行第 2 列" in second["hint"]
    assert "c_{11}" in first["steps"][0]["formula"] and "c_{22}" in second["steps"][0]["formula"]


def test_row_reduction_feedback_stays_on_the_intermediate_row():
    out = review_transcript("秩：[1,2;2,4]\n[1,3;0,0]\n2")
    first, second = out["issues"]
    assert "中间矩阵" in first["hint"]
    assert "中间矩阵" not in second["explanation"] and "主元" in second["explanation"]


def test_determinant_keeps_correct_expansion_and_marks_only_wrong_arithmetic():
    out = review_transcript("行列式：[1,2;3,4]\n=1×4-2×3\n=2")
    assert [issue["line"] for issue in out["issues"]] == [3]
    assert r"\cdot" in out["rows"][1]["tex"]
    assert review_transcript("行列式：[1,2;3,4]\nx-x-2")["status"] == "uncertain"


@pytest.mark.parametrize(
    ("kind", "answer"),
    [
        ("derivative", "18*x+6"),
        ("limit", "3"),
        ("integral", "x^3+C"),
        ("definite", "1"),
        ("determinant", "2"),
        ("matmul", "[3,5;1,3]"),
        ("inverse", "[1/2,-1/2;-1/2,3/2]"),
        ("rank", "1"),
        ("system", "[3,1]"),
        ("rref", "[1,0,1;0,1,1]"),
        ("eigenvalues", "[4,2]"),
    ],
)
def test_each_practice_template_can_be_graded(kind, answer):
    seed = bytes(32)
    question, tex, hint = university.variant(kind, seed, 1)
    assert tex and hint and question != university.variant(kind, seed, 2)[0]
    result = university.compute(kind, question, [answer])
    assert result["checks"] == [True] and result["steps"]
