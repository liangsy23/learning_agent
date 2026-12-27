"""Pure, synthetic examples. Neither databases nor inference services are needed."""

from fractions import Fraction
from itertools import product

import pytest

from learning.ink_algebra import check


@pytest.mark.parametrize(
    "kind,problem,answers,checks",
    [
        ("determinant", "[1,2,3;0,4,5;1,0,6]", ["21", "22"], [False, True]),
        ("determinant", "[[-3/5,1],[0,2]]", ["-1.2"], [True]),
        ("determinant", "[1,1;1,0.5]", ["-((1)/(2))"], [True]),
        ("determinant", "[0,1;1,0]", ["1", "-1"], [False, True]),
        ("determinant", "[1,2,3,4;4,3,2,1;0,0,1,0;0,0,0,1]", ["-5"], [True]),
        ("matmul", "[1,2;3,4]*[5,6;7,8]", ["[19,22;43,50]", "[23,34;31,46]"], [True, False]),
        ("matmul", "[[1,2,3],[1,0,2]]×[1/2;2;-1]", ["[1.5;-3/2]"], [True]),
        ("inverse", "[[2,1],[1,1]]", ["[1,1|0,1;0,-1|1,-2]", "[1,-1;-1,2]"], [True, True]),
        ("inverse", "[0,1;2,0]", ["[0,1/2;1,0]"], [True]),
        ("inverse", "[1,2;2,4]", ["不可逆"], [True]),
        ("rank", "[0,0;0,0]", ["0"], [True]),
        ("rank", "[1,2,3;2,4,6]", ["[1,2,3;0,0,0]", "1"], [True, True]),
        ("system", "[2,1,5;1,-1,1]", ["[1,-1,1;0,3,3]", "x=2,y=1"], [True, True]),
        ("system", "[2,1|5;1,-1|1]", ["[1,2]", "y=1,x=2", "[[2],[1]]"], [False, True, True]),
        ("system", "[1,1,1,6;1,1,0,3;1,0,0,1]", ["x_1=1,x_2=2,x_3=3"], [True]),
        ("system", "[1,1,3;1,-1,1;2,0,4]", ["[2,1]"], [True]),
        ("system", "[1,1,2;1,1,3]", ["无解"], [True]),
        ("system", "[1,1,2;2,2,4]", ["无穷多解"], [True]),
        ("rref", "[1,2,3;2,4,6]", ["[0,0,0;1,2,3]", "[1,2,3;0,0,0]"], [True, True]),
        ("rref", "[1,2,3;2,4,6]", ["[0,0,0;1,2,3]"], [False]),
        ("rref", "[0,1,3;1,2,4]", ["[1,0,-2;0,1,3]"], [True]),
        ("eigenvalues", "[2,1;1,2]", ["[3,1]", "[2,2]"], [True, False]),
        ("eigenvalues", "[0.5,1;0,0.5]", ["[1/2,.5]"], [True]),
        ("eigenvalues", "[2,1,1;1,2,1;1,1,2]", ["[1,1,4]", "[1,2,3]"], [True, False]),
        ("eigenvalues", "[1,1/2,0;1/2,1,0;0,0,-1]", ["[1/2,-1,3/2]"], [True]),
        ("eigenvalues", "[0,0,0;-1,2,0;0,3,-1]", ["[-1,0,2]"], [True]),
    ],
)
def test_exact_algebra(kind, problem, answers, checks):
    result = check(kind, problem, answers)
    assert result["checks"] == checks
    assert result["title"] and result["hint"] and result["explanation"]
    assert len(result["answer_tex"]) == len(answers)
    assert result["steps"] and any(step.get("emphasis") for step in result["steps"])
    formulas = [result["problem_tex"], *result["answer_tex"]]
    for step in result["steps"]:
        assert step["heading"] and step["label"]
        formulas.append(step["formula"])
        if "working" in step:
            formulas.append(step["working"])
    assert all(f and "$" not in f and "\n" not in f for f in formulas)


@pytest.mark.parametrize(
    "kind,problem,wrong,final",
    [
        ("rank", "[1,2;2,4]", "[1,3;0,0]", "1"),
        ("rref", "[1,2;2,4]", "[1,3;0,0]", "[1,2;0,0]"),
        ("system", "[2,1,5;1,-1,1]", "[1,-1,1;0,3,4]", "[2,1]"),
        ("inverse", "[2,1;1,1]", "[1,1,0,1;0,-1,1,-1]", "[1,-1;-1,2]"),
    ],
)
def test_wrong_intermediate_cannot_be_hidden_by_final_answer(kind, problem, wrong, final):
    result = check(kind, problem, [wrong, final])
    assert result["checks"] == [False, True]
    assert "中间矩阵" in result["explanation"]
    assert any(r"\gets" in step.get("working", "") for step in result["steps"])


@pytest.mark.parametrize(
    "kind,problem,answers",
    [
        ("system", "[2,1,5;1,-1,1]", ["[1,-1,1;0,3,3]"]),
        ("rank", "[1,2;2,4]", ["[1,2;0,0]"]),
        ("inverse", "[2,1;1,1]", ["[1,0,1,-1;0,1,-1,2]"]),
        ("system", "[2,1,5;1,-1,1]", ["x=2,x=1"]),
        ("system", "[1,2,3]", ["[1,1]"]),
        ("system", "[1|2,3]", ["[1,1]"]),
        ("system", "[1;2]", ["[2]"]),
        ("inverse", "[1,0,3;0,2,3]", ["[1,1]"]),
        ("matmul", "[1,2]*[1,2]", ["[1,2]"]),
        ("matmul", "[1]*[2]*[3]", ["[6]"]),
        ("rank", "[1,2;3]", ["1"]),
        ("rank", "[1,2,3,4,5]", ["1"]),
        ("rank", "[1;2;3;4;5]", ["1"]),
        ("rank", "[[[1]]]", ["1"]),
        ("rank", "[1/0]", ["1"]),
        ("rank", "[2 2]", ["1"]),
        ("rank", "[__import__('os')]", ["1"]),
        ("determinant", "[1]", [r"\href{abc}{x}"]),
        ("determinant", "[1]", ["1" * 13]),
        ("determinant", "[1]", ["1e10"]),
        ("eigenvalues", "[0,1;-1,0]", ["[1,-1]"]),
        ("eigenvalues", "[1,1;1,-1]", ["[1.414,-1.414]"]),
        ("eigenvalues", "[1,1;0,1]", ["[1]"]),
        ("eigenvalues", "[0,1,0;0,0,1;2,0,0]", ["[1,2,3]"]),
        ("eigenvalues", "[1024,1,1;1,2,1;1,1,2]", ["[1,2,3]"]),
        ("rank", "[1]", []),
        ("rank", "[1]", ["1"] * 33),
        ("rank", "[1]", ["1" * 1025]),
        ("rank", "[1]", ["1", None]),
        ("unsupported", "[1]", ["1"]),
    ],
)
def test_refuse_unreliable_inputs(kind, problem, answers):
    with pytest.raises(ValueError):
        check(kind, problem, answers)


def test_row_space_and_inverse_exhaustive_for_small_integer_entries():
    for a, b, c, d in product(range(-1, 2), repeat=4):
        mat = f"[{a},{b};{c},{d}]"
        det = a * d - b * c
        rank = 2 if det else int(any((a, b, c, d)))
        assert check("rank", mat, [str(rank)])["checks"] == [True]
        if det:
            answer = "[{},{};{},{}]".format(*(Fraction(x, det) for x in (d, -b, -c, a)))
        else:
            answer = "不可逆"
        assert check("inverse", mat, [answer])["checks"] == [True]
