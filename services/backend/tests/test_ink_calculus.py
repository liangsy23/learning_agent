"""Synthetic university calculus problems only. No model, service or DB is used."""

import re

import pytest

from learning.ink_calculus import check


def reviewed(kind, problem, *answers):
    result = check(kind, problem, list(answers))
    assert set(result) == {"problem_tex", "answer_tex", "checks", "steps", "title", "hint", "explanation"}
    assert all(result[k] for k in ("title", "hint", "explanation"))
    assert all(type(value) is bool for value in result["checks"])
    assert len(result["checks"]) == len(result["answer_tex"]) == len(answers)
    assert 2 <= len(result["steps"]) <= 3
    assert result["steps"][-1]["emphasis"] is True
    formulas = [result["problem_tex"], *result["answer_tex"]]
    for step in result["steps"]:
        assert step["label"] and step["heading"]
        formulas.append(step["formula"])
        if "working" in step:
            formulas.append(step["working"])
    assert all(t and not re.search(r"[$\r\n]", t) for t in formulas)
    return result


@pytest.mark.parametrize(
    ("problem", "right", "wrong", "rule"),
    [
        ("x^2*sin(x)", "2*x*sin(x)+x^2*cos(x)", "2*x*cos(x)", "乘积法则"),
        ("x^2sin(x)", "2xsin(x)+x^2cos(x)", "2xcos(x)", "乘积法则"),
        ("sin(2*x)", "2*cos(2*x)", "cos(2*x)", "链式法则"),
        ("sin(πx)", "pi*cos(pi*x)", "cos(pi*x)", "链式法则"),
        ("cos(x^2)", "-2*x*sin(x^2)", "2*x*sin(x^2)", "链式法则"),
        ("(3*x+1)^2", "18*x+6", "2*(3*x+1)", "链式法则"),
        ("e^(2*x)", "2exp(2*x)", "exp(2*x)", "链式法则"),
        ("3*x^3", "9x^2", "3x^2", "幂"),
        ("-x^2", "-2*x", "2*x", "幂"),
        ("x/(x^2+1)", "(1-x^2)/(x^2+1)^2", "1/(1+x^2)", "商法则"),
        ("sqrt(x)", "1/(2*sqrt(x))", "2*sqrt(x)", "求导"),
        ("ln(x)", "1/x", "1", "求导"),
        ("ln(abs(x))", "1/x", "1", "求导"),
    ],
)
def test_derivative(problem, right, wrong, rule):
    result = reviewed("derivative", problem, wrong, right)
    assert result["checks"] == [False, True]
    assert rule in result["title"]


def test_no_correction_or_cancellation_in_transcription():
    result = reviewed("derivative", "x+x", "1+1", "2-2+3", "x-x+2")
    assert result["problem_tex"] == "f(x)=x+x"
    assert result["answer_tex"] == ["1+1", "2-2+3", "x-x+2"]
    assert result["checks"] == [True, False, True]


@pytest.mark.parametrize(
    ("problem", "expected"),
    [
        ("x->0,sin(x)/x", "1"),
        ("x->0,sin(4x)/x", "4"),
        ("x->0,(1-cos(x))/x^2", "1/2"),
        ("x->0,(1-cos(3*x))/x^2", "9/2"),
        ("x->1,(x^2-1)/(x-1)", "2"),
        ("x->0,ln(1+x)/x", "1"),
        ("x->+oo,(3*x^2+1)/(2*x^2-1)", "3/2"),
        ("x->-∞,(2*x^2+x)/(x^2+1)", "2"),
        ("x->oo,1/(x^3+1)", "0"),
        ("x→0,(exp(x)-1)/x", "1"),
    ],
)
def test_finite_limits(problem, expected):
    assert reviewed("limit", problem, expected, "5")["checks"] == [True, False]


@pytest.mark.parametrize(
    ("problem", "expected", "missing"),
    [
        ("2*x", "x^2+C", "x^2"),
        ("7*x^2", "7*x^3/3+C", "7*x^3/3+5"),
        ("x^2+2*x-1", "x^3/3+x^2-x+C", "x^3/3+x^2-x"),
        ("sin(3*x)", "-cos(3*x)/3+C", "-cos(3*x)/3"),
        ("cos(x)^2", "x/2+sin(2*x)/4+C", "x/2+sin(2*x)/4"),
        ("2*x*cos(x^2)", "sin(x^2)+C", "sin(x^2)"),
        ("1/x", "ln(abs(x))+C", "ln(abs(x))"),
        ("2*x/(1+x^2)", "ln(1+x^2)+C", "ln(1+x^2)"),
        ("1/(1+x^2)", "atan(x)+C", "atan(x)"),
        ("0", "C", "0"),
    ],
)
def test_antiderivative_must_include_an_arbitrary_constant(problem, expected, missing):
    result = reviewed("integral", problem, "5*x+C", expected, missing)
    assert result["checks"] == [False, True, False]
    assert reviewed("integral", problem, missing, expected)["checks"] == [True, True]
    assert "+C" in result["explanation"]
    assert "漏写" in reviewed("integral", problem, missing)["title"]


@pytest.mark.parametrize(
    ("problem", "right", "wrong"),
    [
        ("0,1,x^2", "1/3", "0.333333"),
        ("0,1,6*x^2", "2", "3"),
        ("0,pi,sin(x)", "2", "-2"),
        ("pi,0,sin(x)", "-2", "2"),
        ("0,pi/2,cos(x)", "1", "0"),
        ("0,1,sqrt(x)", "2/3", "3/2"),
        ("-1,1,x^3", "0", "1/2"),
    ],
)
def test_definite_integral_uses_ordered_endpoints_and_exact_arithmetic(problem, right, wrong):
    assert reviewed("definite", problem, right, wrong)["checks"] == [True, False]


@pytest.mark.parametrize(
    ("kind", "problem", "answer"),
    [
        ("unknown", "x", "1"),
        ("derivative", "x", "x/x"),
        ("derivative", "abs(x)", "1"),
        ("derivative", "x", "1+C"),
        ("derivative", "x", "d/dx(x)"),
        ("derivative", "x", "2="),
        ("limit", "x->0+,1/x", "1"),
        ("limit", "x->0,abs(x)/x", "1"),
        ("limit", "x->0,1/x^2", "0"),
        ("limit", "x->0,sin(1/x)", "1"),
        ("limit", "x->0,sqrt(x)", "0"),
        ("limit", "x->0,sin(x)/x", "sin(x)/x"),
        ("limit", "x->oo,x^2", "0"),
        ("integral", "1/x", "ln(x)+C"),
        ("integral", "2*x", "x^2+C*x"),
        ("integral", "2*x", "x^2+sin(C)"),
        ("integral", "sin(x^3)", "cos(x)+C"),
        ("definite", "0,1,1/x", "0"),
        ("definite", "1,-1,x/x", "2"),
        ("definite", "-2,1,1/(2*x-1)", "1"),
        ("definite", "-1,2,sqrt(x)", "0"),
        ("definite", "x,1,x^2", "0"),
        ("definite", "0,1,x^2", "x^3/3"),
    ],
)
def test_unclear_or_unsupported_math_does_not_get_a_grade(kind, problem, answer):
    with pytest.raises(ValueError, match=r"[\u4e00-\u9fff]"):
        check(kind, problem, [answer])


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "()",
        "x=4",
        "y+3",
        "sin x",
        "x^x",
        "2^2^3",
        "x^99",
        "(x^8)^8",
        "x^(-12)",
        "1/0",
        "1/(x-x)",
        "sqrt(-1)",
        "ln(0)",
        "NaN",
        "oo",
        "1.2.3",
        "1 2",
        "1" * 22,
        "x+" * 40 + "1",
        "(" * 15 + "x" + ")" * 15,
        "x" * 193,
        "(x).__class__",
        "Symbol('x')",
        r"\input{bad}",
        r"\frac{1}{x}",
        "[x]",
        "foo(2)",
    ],
)
def test_rejects_non_grammar_and_excessive_inputs(bad):
    for problem, answer in ((bad, "0"), ("x", bad)):
        with pytest.raises(ValueError, match=r"[\u4e00-\u9fff]"):
            check("derivative", problem, [answer])


def test_limit_number_of_candidates():
    for answers in ([], ["1"] * 11):
        with pytest.raises(ValueError):
            check("derivative", "x", answers)
