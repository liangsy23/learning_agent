"""Exact, bounded single-variable calculus checks. No model output becomes executable math."""

import re

import sympy as s

from .ink_expression import C, X, parse

_UNKNOWN = "未能可靠地核对这道题，请简化算式或补充完整步骤。"
_DOMAIN = "请核对实数定义域，答案必须在原题的区间上成立。"
_LIMIT = "暂时只核对存在且有限的双侧极限或无穷远处的有限极限。"


def _tex(expr):
    if (
        expr.has(s.nan, s.zoo, s.oo, -s.oo, s.Piecewise, s.Limit, s.Derivative, s.Integral)
        or s.count_ops(expr) > 72
    ):
        raise ValueError(_UNKNOWN)
    return s.latex(expr, ln_notation=True)


def _step(heading, label, formula, *, working=None, final=False):
    result = {"heading": heading, "label": label, "formula": formula}
    if working:
        result["working"] = working
    if final:
        result["emphasis"] = True
    return result


def _finite(value):
    if value.free_symbols or value.is_real is not True or value.is_finite is not True:
        raise ValueError("这里需要一个有限的实数常量。")
    return value


def _same(left, right, domain=s.S.Reals):
    """Require a symbolic identity to pass. A counterexample can only disprove one."""
    difference = left - right
    if difference == 0:
        return True
    if difference.is_rational_function(X):
        difference = s.cancel(difference)
    else:
        difference = s.simplify(difference)
    if difference.is_zero is not None:
        return bool(difference.is_zero)
    for point in (0, 1, -1, 2, -2, s.Rational(1, 2), 3, -3):
        if domain.contains(point) is s.true:
            value = difference.subs(X, point)
            if value.is_finite is True and value.is_zero is False:
                return False
    raise ValueError(_UNKNOWN)


def _diff(value):
    # d ln|u| = u'/u only on intervals where u is nonzero. This restriction is
    # recorded by the parser and must already hold over the comparison domain.
    value = value.replace(
        lambda v: v.func == s.log and v.args[0].func == s.Abs, lambda v: s.log(v.args[0].args[0] ** 2) / 2
    )
    if value.has(s.Abs, s.sign):
        raise ValueError("绝对值的分段可导性需要单独讨论。")
    return s.diff(value, X)


def _derivative(problem, answers):
    expr = parse(problem)
    f = expr.value
    result = _diff(f)
    numerator, denominator = f.as_numer_denom()
    constant, dependent = f.as_independent(X, as_Add=False)
    factors = s.Mul.make_args(dependent)
    if denominator.has(X) and numerator.has(X):
        u, v = numerator, denominator
        rule = "商法则"
        hint = "分母是否平方？分子中的两项相减时顺序对吗？"
        explanation = "用分子导数乘分母，减去分子乘分母导数，再除以分母的平方。"
        working = r"\left(\frac{u}{v}\right)'=\frac{u'v-uv'}{v^2}"
    elif len(factors) >= 2:
        u, v = constant * factors[0], s.Mul(*factors[1:])
        rule = "乘积法则"
        hint = "两个因子都随 x 变化，分别对它们求导后应留下几项？"
        explanation = "先对第一个因子求导并保留第二个，再交换角色，把两项相加。"
        working = r"(uv)'=u'v+uv'"
    else:
        u = v = None
    if u is not None:
        steps = [
            _step("拆分函数", "把两部分分别记为 u 和 v", rf"u={_tex(u)},\quad v={_tex(v)}"),
            _step("分别求导", "先算出两部分的导数", rf"u'={_tex(_diff(u))},\quad v'={_tex(_diff(v))}"),
        ]
    elif dependent.func == s.log and dependent.args[0].func == s.Abs:
        inner = dependent.args[0].args[0]
        rule = "对数求导"
        hint = "绝对值内的函数在哪些点不为零？"
        explanation = "在内层函数不为零的区间内，对数绝对值的导数等于内层导数除以内层函数。"
        steps = [
            _step(
                "确认内层函数", "在内层函数非零的区间内求导", rf"u={_tex(inner)},\quad u'={_tex(_diff(inner))}"
            )
        ]
        working = r"(\ln |u|)'=\frac{u'}{u}"
    elif (dependent.is_Function or dependent.is_Pow) and dependent.args[0] != X and dependent.has(X):
        inner = dependent.args[0]
        t = s.Symbol("u", real=True)
        outer = constant * dependent.xreplace({inner: t})
        rule = "链式法则"
        hint = "外层求导之后，是否还要乘以内层函数的导数？"
        explanation = "把内层函数记作 u。先对 u 求导，再乘以 u 对 x 的导数。"
        steps = [
            _step("找出内层", "求出内层函数及其导数", rf"u={_tex(inner)},\quad u'={_tex(_diff(inner))}"),
            _step(
                "对外层求导",
                "暂时把 u 当作自变量",
                rf"\frac{{d}}{{du}}\left({_tex(outer)}\right)={_tex(s.diff(outer, t))}",
            ),
        ]
        working = r"\frac{df}{dx}=\frac{df}{du}\cdot\frac{du}{dx}"
    elif dependent in (s.sin(X), s.cos(X), s.log(X), s.atan(X), s.exp(X)) or (
        dependent.is_Pow and dependent.base == X and not dependent.exp.is_integer
    ):
        rule = "基本求导公式"
        hint = "基本函数的导数和原函数相同吗？注意符号和常数倍。"
        explanation = "先应用基本函数求导公式，再保留原有的常数系数。"
        steps = [
            _step(
                "应用基本公式", "先对基本函数求导", rf"\left({_tex(dependent)}\right)'={_tex(_diff(dependent))}"
            )
        ]
        working = None
    else:
        polynomial = f.is_polynomial(X)
        rule = "幂函数求导" if polynomial else "基本求导公式"
        hint = "常数项的导数是多少？各项的系数是否保留？"
        explanation = (
            "逐项求导。非常数项把指数乘到系数上，再把指数减一。常数项的导数是零。"
            if polynomial
            else "先求基本函数的导数，再乘回常数系数。各项相加时可以逐项求导。"
        )
        working = None
        if polynomial:
            steps = [_step("应用幂法则", "对正整数次幂降一次，常数项求导为零", r"(x^n)'=nx^{n-1},\quad (c)'=0")]
        else:
            steps = [_step("逐项求导", "先保留常数倍，分别求导", r"(au+bv)'=au'+bv'")]
    steps.append(_step(rule, "合并各项，得到导函数", rf"f'(x)={_tex(result)}", working=working, final=True))
    checks = []
    for answer in answers:
        if expr.domain.is_subset(answer.domain) is not True:
            raise ValueError(_DOMAIN)
        checks.append(_same(answer.value, result, expr.domain))
    return "f(x)=" + expr.tex, checks, steps, "核对" + rule, hint, explanation


def _primitive_term(term):
    """Explicit integration rules. Reject anything outside this family."""
    if term.is_polynomial(X) and s.degree(term, X) <= 12:
        return s.Poly(term, X).integrate().as_expr()
    coefficient, body = term.as_independent(X, as_Add=False)
    if body == 1 / (1 + X**2):
        return coefficient * s.atan(X)
    for atom in s.Mul.make_args(body):
        if atom.func in (s.sin, s.cos, s.exp):
            g = atom.args[0]
            antiderivative = {s.sin: -s.cos(g), s.cos: s.sin(g), s.exp: atom}[atom.func]
        elif atom.is_Pow and atom.exp.is_Rational:
            g, n = atom.args
            if g.func in (s.sin, s.cos) and n == 2 and body == atom:
                inside = g.args[0]
                slope = _diff(inside)
                if not slope.has(X) and slope.is_nonzero:
                    sign = -1 if g.func == s.sin else 1
                    return coefficient * (X / 2 + sign * s.sin(2 * inside) / (4 * slope))
            antiderivative = s.log(s.Abs(g)) if n == -1 else g ** (n + 1) / (n + 1)
        else:
            continue
        slope = _diff(g)
        if slope == 0:
            continue
        ratio = s.cancel(term / atom / slope)
        if not ratio.has(X):
            return ratio * antiderivative
    raise ValueError("这一项暂时无法可靠积分，请改用基本幂函数、三角函数或简单换元题。")


def _integral(problem, answers, definite):
    parts = problem.split(",")
    if len(parts) != (3 if definite else 1):
        raise ValueError("定积分请按“下限,上限,被积函数”填写，不定积分只需填写被积函数。")
    f = parse(parts[-1], closed=definite)
    if definite:
        lower, upper = (parse(t) for t in parts[:2])
        a, b = _finite(lower.value), _finite(upper.value)
        span = s.Interval(s.Min(a, b), s.Max(a, b))
        if span.is_subset(f.domain) is not True:
            raise ValueError("积分区间有奇点或超出定义域，请单独讨论反常积分。")
    if f.value.has(s.Abs):
        raise ValueError("含绝对值的被积函数需要分区间讨论。")
    primitive = sum((_primitive_term(t) for t in s.Add.make_args(f.value)), s.S.Zero)
    if not _same(_diff(primitive), f.value, f.domain):
        raise ValueError(_UNKNOWN)
    bounds = rf"_{{{lower.tex}}}^{{{upper.tex}}}" if definite else ""
    tex = rf"\int{bounds} \left({f.tex}\right)\,dx"
    instruction = "对原函数求导应还原被积函数"
    working = None
    if f.value.is_polynomial(X) and f.value.has(X):
        instruction = "每项指数加一，再除以新的指数"
        working = r"\int x^n\,dx=\frac{x^{n+1}}{n+1}+C\quad(n\ne -1)"
    elif f.value.has(s.sin, s.cos):
        instruction = "核对三角函数的符号和内层导数"
    first = _step("求一个原函数", instruction, "F(x)=" + _tex(primitive), working=working)
    if definite:
        fa, fb = (_finite(s.simplify(primitive.subs(X, point))) for point in (a, b))
        result = s.simplify(fb - fa)
        checks = [_same(_finite(v.value), result) for v in answers]
        steps = [
            first,
            _step(
                "代入上下限",
                "分别计算原函数在两端的值",
                rf"F\left({_tex(b)}\right)={_tex(fb)},\quad F\left({_tex(a)}\right)={_tex(fa)}",
            ),
            _step(
                "上限值减下限值",
                "按题目给出的上下限顺序相减",
                rf"\left({_tex(fb)}\right)-\left({_tex(fa)}\right)={_tex(result)}",
                working=r"\int_a^b f(x)\,dx=F(b)-F(a)",
                final=True,
            ),
        ]
        return (
            tex,
            checks,
            steps,
            "核对定积分的上下限",
            "是否用原函数在上限的值减去下限的值？",
            "先求原函数，再代入上限和下限。两端的积分常数相减后抵消。",
        )
    checks = []
    missing_only = True
    for index, answer in enumerate(answers):
        if f.domain.is_subset(answer.domain) is not True:
            raise ValueError(_DOMAIN)
        if answer.value.has(C):
            coefficient = s.diff(answer.value, C)
            if coefficient.free_symbols or not coefficient.is_nonzero:
                raise ValueError("积分常数应是独立的加法项，请使用 +C。")
        matches = _same(_diff(answer.value), f.value, f.domain)
        missing_only &= matches
        # A primitive may be computed first. Only the final family needs +C.
        checks.append(matches and (index < len(answers) - 1 or answer.value.has(C)))
    steps = [
        first,
        _step("求导检验", "将原函数求导，与题目对照", rf"F'(x)={_tex(f.value)}"),
        _step(
            "写出全部原函数",
            "在每个连续区间上补上任意常数",
            _tex(primitive) + "+C" if primitive != 0 else "C",
            final=True,
        ),
    ]
    title = "不定积分漏写了 +C" if missing_only and not all(checks) else "核对不定积分"
    return (
        tex,
        checks,
        steps,
        title,
        "把答案求导能否还原被积函数？是否写出了任意常数？",
        "原函数求导应等于被积函数。加上任意常数后导数不变，所以不定积分要写出 +C。",
    )


def _limit_steps(f, point, result):
    final = _step("得到极限", "化简后取极限", "L=" + _tex(result), final=True)
    num, den = f.as_numer_denom()
    if point in (s.oo, -s.oo):
        degree = s.degree(den, X)
        top, bottom = s.expand(num / X**degree), s.expand(den / X**degree)
        return (
            [
                _step(
                    "比较最高次幂", "分子分母同除以分母的最高次幂", rf"\frac{{{_tex(top)}}}{{{_tex(bottom)}}}"
                ),
                final,
            ],
            "核对无穷远处的极限",
            "分子和分母的最高次幂分别是多少？",
            "分子分母同除以分母的最高次幂。带有正次幂分母的常数项趋于零。",
        )
    if point == 0:
        for trig in f.atoms(s.sin, s.cos):
            inner = trig.args[0]
            k = s.cancel(inner / X)
            if k.has(X) or not k.is_nonzero:
                continue
            if trig.func == s.sin:
                factor = s.cancel(f * X / trig)
                if not factor.has(X):
                    return (
                        [
                            _step(
                                "凑出标准极限",
                                "令正弦的自变量和分母一致",
                                rf"{_tex(factor * k)}\cdot\frac{{\sin\left({_tex(inner)}\right)}}{{{_tex(inner)}}}",
                            ),
                            _step(
                                "应用基本极限", "自变量趋于零时，比值趋于一", r"\lim_{u\to 0}\frac{\sin u}{u}=1"
                            ),
                            final,
                        ],
                        "核对正弦极限",
                        "正弦里的自变量和分母相同吗？",
                        "分子分母配成相同自变量后使用正弦基本极限，保留前面的常数倍。",
                    )
            elif not s.cancel(f * X**2 / (1 - trig)).has(X):
                return (
                    [
                        _step(
                            "使用半角公式",
                            "把余弦之差改写为正弦的平方",
                            r"1-\cos u=2\sin^2\left(\frac{u}{2}\right)",
                        ),
                        _step(
                            "应用基本极限",
                            "令正弦的自变量与分母相同",
                            r"\lim_{u\to 0}\frac{1-\cos u}{u^2}=\frac{1}{2}",
                        ),
                        final,
                    ],
                    "核对余弦极限",
                    "用半角公式后，分母中与角度对应的系数也平方了吗？",
                    "使用半角公式，再用正弦基本极限。注意自变量缩放时的平方因子。",
                )
    if f.is_rational_function(X):
        reduced = s.cancel(f)
        return (
            [_step("化简有理式", "先约去可消去的公因式，再代入趋近值", _tex(reduced)), final],
            "核对有理式极限",
            "直接代入若得到零比零，可以先约去哪一项？",
            "极限考察趋近点附近的值。在去心邻域内化简有理式，再代入趋近值。",
        )
    return (
        [
            _step(
                "核对两侧",
                "左极限和右极限必须相等",
                rf"\lim_{{x\to {_tex(point)}^-}}f(x)=\lim_{{x\to {_tex(point)}^+}}f(x)={_tex(result)}",
            ),
            final,
        ],
        "核对双侧极限",
        "从左右两侧靠近时，函数值是否趋向同一数值？",
        "双侧极限存在要求左右两个单侧极限都存在并且相等。",
    )


def _limit(problem, answers):
    head, separator, text = problem.partition(",")
    match = re.fullmatch(r"\s*x\s*(?:->|→)\s*(.+?)\s*", head)
    if not separator or not match:
        raise ValueError("极限题请按“x->0, sin(x)/x”填写。")
    target = match[1]
    expr = parse(text)
    f = expr.value
    if re.fullmatch(r"[+-]?(?:oo|inf|infinity|∞)", target, re.IGNORECASE):
        point = -s.oo if target.startswith("-") else s.oo
        point_tex = s.latex(point)
        if not f.is_rational_function(X) or (expr.domain.inf if point == -s.oo else expr.domain.sup) != point:
            raise ValueError("无穷远处暂时只核对有理函数的有限极限。")
        result = s.limit(f, X, point)
    else:
        p = parse(target)
        point, point_tex = _finite(p.value), p.tex
        if expr.domain.closure.interior.contains(point) is not s.true:
            raise ValueError(_LIMIT)
        result = s.limit(f, X, point, dir="+")
        left = s.limit(f, X, point, dir="-")
        if (
            not left.is_finite
            or not result.is_finite
            or left.has(s.AccumBounds)
            or result.has(s.AccumBounds)
            or not _same(left, result)
        ):
            raise ValueError(_LIMIT)
    if not result.is_finite or not result.is_real or result.free_symbols:
        raise ValueError(_LIMIT)
    checks = [_same(_finite(v.value), result) for v in answers]
    tex = rf"\lim_{{x\to {point_tex}}}\left({expr.tex}\right)"
    return tex, checks, *_limit_steps(f, point, result)


def check(kind: str, problem: str, answers: list[str]) -> dict:
    if (
        not isinstance(problem, str)
        or len(problem) > 192
        or not isinstance(answers, list)
        or not 1 <= len(answers) <= 10
        or kind not in ("derivative", "limit", "integral", "definite")
    ):
        raise ValueError("请逐行填写一道完整的高数题和作答。")
    try:
        parsed = [parse(v, allow_constant=kind == "integral") for v in answers]
        if kind == "derivative":
            data = _derivative(problem, parsed)
        elif kind == "limit":
            data = _limit(problem, parsed)
        else:
            data = _integral(problem, parsed, kind == "definite")
        tex, checks, steps, title, hint, explanation = data
        return {
            "problem_tex": tex,
            "answer_tex": [v.tex for v in parsed],
            "checks": checks,
            "steps": steps,
            "title": title,
            "hint": hint,
            "explanation": explanation,
        }
    except ValueError as exc:
        if re.search(r"[\u4e00-\u9fff]", str(exc)):
            raise
        raise ValueError(_UNKNOWN) from None
    except (ArithmeticError, NotImplementedError, TypeError, AttributeError, RecursionError, s.PolynomialError):
        raise ValueError(_UNKNOWN) from None
