"""Small mathematical grammar. Only known tokens become SymPy nodes or rendered TeX."""

import re
from dataclasses import dataclass

import sympy as sp

X, C = sp.symbols("x C", real=True)
_NAMES = {"x": (X, "x"), "C": (C, "C"), "pi": (sp.pi, r"\pi"), "e": (sp.E, "e"), "E": (sp.E, "e")}
_FUNCTIONS = {
    "sin": (sp.sin, r"\sin"),
    "cos": (sp.cos, r"\cos"),
    "tan": (sp.tan, r"\tan"),
    "exp": (sp.exp, r"\exp"),
    "log": (sp.log, r"\ln"),
    "ln": (sp.log, r"\ln"),
    "atan": (sp.atan, r"\arctan"),
    "arctan": (sp.atan, r"\arctan"),
    "sqrt": (sp.sqrt, ""),
    "abs": (sp.Abs, ""),
}
_TOKEN = re.compile(r"\s+|[0-9]+(?:\.[0-9]+)?|[A-Za-z]+|\*\*|[()+*/^-]")
_COMPLEX = "算式过于复杂，请减少嵌套、数字位数或幂次。"
_SYNTAX = "请使用完整的单变量算式，函数参数要加括号。"
_DOMAIN = "暂时无法确认实数定义域，请核对分母、根号和对数。"


@dataclass(frozen=True)
class Expression:
    value: sp.Expr
    tex: str
    domain: sp.Set


def _bounded(value):
    if value.has(sp.nan, sp.zoo, sp.oo, -sp.oo) or value.is_real is False:
        raise ValueError(_DOMAIN)
    if sp.count_ops(value) > 48 or any(
        max(abs(int(n.p)).bit_length(), int(n.q).bit_length()) > 96 for n in value.atoms(sp.Rational)
    ):
        raise ValueError(_COMPLEX)
    for power in value.atoms(sp.Pow):
        if power.exp.is_Rational and abs(power.exp) > 16:
            raise ValueError(_COMPLEX)
    return value


def _region(expr, relation):
    """Keep restrictions before simplification, even if x/x later cancels."""
    if expr.has(C):
        raise ValueError(_DOMAIN)
    known = {"nonzero": expr.is_nonzero, "positive": expr.is_positive, "closed": expr.is_nonnegative}[relation]
    if known is not None:
        if known:
            return sp.S.Reals
        raise ValueError(_DOMAIN)
    if expr.func == sp.Abs and relation == "positive":
        return _region(expr.args[0], "nonzero")
    if relation == "nonzero":
        if expr.is_Mul:
            return sp.Intersection(*(_region(term, relation) for term in expr.args))
        if expr.is_Pow or expr.func == sp.Abs:
            return _region(expr.args[0], relation)
    if not expr.is_polynomial(X):
        raise ValueError(_DOMAIN)
    if sp.degree(expr, X) > 2:
        if relation == "nonzero" and sp.degree(expr, X) <= 4 and sp.Poly(expr, X).domain.is_Exact:
            return sp.S.Reals - sp.FiniteSet(*sp.real_roots(expr))
        raise ValueError(_DOMAIN)
    condition = {"nonzero": sp.Ne, "positive": sp.Gt, "closed": sp.Ge}[relation](expr, 0)
    result = sp.solve_univariate_inequality(condition, X, relational=False)
    if result == sp.S.EmptySet or result.has(sp.ConditionSet, sp.ImageSet):
        raise ValueError(_DOMAIN)
    return result


class _Parser:
    def __init__(self, text, allow_constant, closed):
        if not isinstance(text, str) or not text.strip() or len(text) > 192:
            raise ValueError(_SYNTAX)
        text = text.replace("π", " pi ").translate(str.maketrans("−×·÷（）", "-**/()"))
        self.tokens = []
        pos = 0
        while pos < len(text):
            match = _TOKEN.match(text, pos)
            if not match:
                raise ValueError(_SYNTAX)
            pos = match.end()
            token = match[0]
            if token.startswith("x") and token[1:] in _FUNCTIONS:
                self.tokens.extend(("x", token[1:]))
            elif token == "pix":
                self.tokens.extend(("pi", "x"))
            elif not token.isspace():
                self.tokens.append("^" if token == "**" else token)
        if len(self.tokens) > 72:
            raise ValueError(_COMPLEX)
        self.tokens.append("")
        self.pos = self.depth = self.functions = 0
        self.allow_constant = allow_constant
        self.closed = closed
        self.domain = sp.S.Reals

    @property
    def token(self):
        return self.tokens[self.pos]

    def pop(self):
        token = self.token
        if not token:
            raise ValueError(_SYNTAX)
        self.pos += 1
        return token

    def restrict(self, value, relation):
        self.domain = self.domain.intersect(_region(value, relation))
        if self.domain == sp.S.EmptySet:
            raise ValueError(_DOMAIN)

    def sum(self):
        value, tex = self.product()
        while self.token in ("+", "-"):
            op = self.pop()
            right, display = self.product()
            value = _bounded(value + right if op == "+" else value - right)
            tex += op + display
        return value, tex

    def product(self):
        value, tex = self.signed_power()
        while self.token in ("*", "/", "(") or self.token.isalpha():
            op = self.pop() if self.token in ("*", "/") else ""
            right, display = self.signed_power()
            if op == "/":
                self.restrict(right, "nonzero")
                value, tex = _bounded(value / right), rf"\frac{{{tex}}}{{{display}}}"
            else:
                value = _bounded(value * right)
                tex += (r"\cdot " if op else " ") + display
        return value, tex

    def signed_power(self):
        sign = self.pop() if self.token in ("+", "-") else ""
        base, tex = self.atom()
        if self.token == "^":
            self.pop()
            prefix = self.pop() if self.token in ("+", "-") else ""
            exponent, power_tex = self.atom()
            if prefix == "-":
                exponent = -exponent
            if base == sp.E:
                self.check_exponential(exponent)
            elif not exponent.is_Rational or exponent.q > 2 or abs(exponent) > 8:
                raise ValueError("目前仅支持较小的整数幂、平方根及自然指数。")
            elif exponent.q == 2:
                self.restrict(base, "closed" if self.closed and exponent > 0 else "positive")
            elif exponent <= 0:
                self.restrict(base, "nonzero")
            base = _bounded(base**exponent)
            tex += "^{" + prefix + power_tex + "}"
        return (-base if sign == "-" else base), sign + tex

    def check_exponential(self, exponent):
        if (
            exponent.has(sp.exp)
            or not exponent.is_polynomial(X)
            or sp.degree(exponent, X) > 3
            or any(abs(n) > 100 for n in exponent.atoms(sp.Rational))
        ):
            raise ValueError(_COMPLEX)

    def group(self):
        self.depth += 1
        if self.depth > 9:
            raise ValueError(_COMPLEX)
        value, tex = self.sum()
        if self.pop() != ")":
            raise ValueError(_SYNTAX)
        self.depth -= 1
        return value, tex

    def atom(self):
        token = self.pop()
        if token[0].isdigit():
            integer, _, decimal = token.partition(".")
            if len(integer) > 5 or len(decimal) > 6:
                raise ValueError(_COMPLEX)
            return sp.Rational(int(integer + decimal), 10 ** len(decimal)), token
        if token in _NAMES:
            if token == "C" and not self.allow_constant:
                raise ValueError("只有不定积分的答案可以包含积分常数 C。")
            return _NAMES[token]
        if token == "(":
            value, tex = self.group()
            return value, rf"\left({tex}\right)"
        if token not in _FUNCTIONS or self.pop() != "(":
            raise ValueError(_SYNTAX)
        self.functions += 1
        if self.functions > 8:
            raise ValueError(_COMPLEX)
        fn, name = _FUNCTIONS[token]
        value, tex = self.group()
        if value.has(C):
            raise ValueError("请将积分常数写为单独的 +C。")
        if fn == sp.log:
            self.restrict(value, "positive")
        elif fn == sp.sqrt:
            self.restrict(value, "closed" if self.closed else "positive")
            return _bounded(sp.sqrt(value)), rf"\sqrt{{{tex}}}"
        elif fn == sp.Abs:
            return _bounded(sp.Abs(value)), rf"\left|{tex}\right|"
        elif fn == sp.exp:
            self.check_exponential(value)
        elif fn == sp.tan:
            self.restrict(sp.cos(value), "nonzero")
        return _bounded(fn(value)), rf"{name}\left({tex}\right)"


def parse(text: str, *, allow_constant=False, closed=False) -> Expression:
    parser = _Parser(text, allow_constant, closed)
    value, tex = parser.sum()
    if parser.token:
        raise ValueError(_SYNTAX)
    return Expression(value, tex, parser.domain)
