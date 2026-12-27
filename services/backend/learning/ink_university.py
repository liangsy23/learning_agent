"""Dispatch one transcribed university problem. Never execute model-supplied code or TeX."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from threading import BoundedSemaphore

TOPICS = {
    "derivative": "求导",
    "limit": "极限",
    "integral": "不定积分",
    "definite": "定积分",
    "determinant": "行列式",
    "matmul": "矩阵乘法",
    "inverse": "逆矩阵",
    "rank": "秩",
    "system": "方程组",
    "rref": "行最简形",
    "eigenvalues": "特征值",
}
ALIASES = {
    **{label: kind for kind, label in TOPICS.items()},
    "求导数": "derivative",
    "导数": "derivative",
    "求极限": "limit",
    "矩阵的秩": "rank",
    "矩阵秩": "rank",
    "矩阵求逆": "inverse",
    "线性方程组": "system",
    "增广矩阵": "system",
    "特征根": "eigenvalues",
    "det": "determinant",
    "inv": "inverse",
    "rank": "rank",
    **{k: k for k in TOPICS},
}
_PREFIX = re.compile(
    r"^(?:求)?(" + "|".join(sorted(ALIASES, key=len, reverse=True)) + r")(?=[:\s\[(]|$)\s*:?\s*(.*)$",
    re.IGNORECASE,
)
_TRANSLATE = str.maketrans(
    {
        "－": "-",
        "−": "-",
        "＋": "+",
        "＝": "=",
        "＊": "*",
        "×": "*",
        "÷": "/",
        "（": "(",
        "）": ")",
        "，": ",",
        "；": ";",
        "：": ":",
        "［": "[",
        "］": "]",
        "′": "'",
        "’": "'",
        "→": "->",
        "π": "pi",
        "²": "^2",
        "³": "^3",
    }
)
_DERIVATIVE = r"(?:[yf]'(?:\(\s*x\s*\))?|dy/dx)"
_LIMIT = re.compile(r"^(?:lim\s*_?\s*)?(?:\{(x\s*->[^{}]+)\}|\((x\s*->[^()]+)\))\s*,?\s*(.+)$")
_SLOTS = BoundedSemaphore(2)
_TIMEOUT = 7
_COMPUTE_ERROR = "本次计算超出可验证范围，请简化算式或分步核对。"


def _plain(text):
    text = text.strip().translate(_TRANSLATE)
    if text.startswith("$") and text.endswith("$"):
        text = text.strip("$").strip()
    text = re.sub(r"^(?:原题|题目|解|答案|答|结果)\s*:\s*", "", text)
    # Only translate familiar notation. Unknown commands reach the rejecting parser intact.
    text = re.sub(r"\\(?:left|right)(?![A-Za-z])", "", text)
    text = re.sub(r"\\(sin|cos|tan|ln|log|exp|pi|lim)(?![A-Za-z])", r"\1", text)
    text = re.sub(r"\\(?:cdot|times)(?![A-Za-z])", "*", text)
    text = text.replace(r"\to ", "->").replace(r"\infty", "oo").replace(r"\,", " ")
    text = re.sub(r"\\to(?=[0-9+\-])", "->", text)
    # Keep TeX bounds grouped: flattening ^{12}x can change the integral to ^1 2x.
    if not re.search(r"(?:\\int|∫)\s*_", text):
        text = re.sub(r"\^\{(-?\d+)\}(?!\d)", r"^\1", text)
    text = re.sub(r"(?<![A-Za-z])(sin|cos|tan|ln|log|exp|atan|arctan)\s+x(?=\s*(?:[-+*/)}]|$))", r"\1(x)", text)
    text = re.sub(r"\\sqrt\{([^{}]+)\}", r"sqrt(\1)", text)
    for _ in range(3):
        text = re.sub(r"\\(?:d|t)?frac\{([^{}]+)\}\{([^{}]+)\}", r"((\1)/(\2))", text)
    return text.strip()


def _integral(text):
    # Explicitly require dx to avoid treating the wrong integration variable as x.
    match = re.fullmatch(r"(?:∫|\\int)\s*(.*?)\s*(?:d|\\mathrm\{d\})\s*x", text)
    if not match:
        return None
    expression = match[1]
    bounds = re.fullmatch(r"_\s*(?:\{([^{}]+)\}|([0-9]))\s*\^\s*(?:\{([^{}]+)\}|([0-9]))\s*(.+)", expression)
    if bounds:
        upper = bounds[3] or bounds[4]
        rhs = re.sub(r"\^\{(-?\d+)\}", r"^\1", bounds[5])
        return "definite", f"{bounds[1] or bounds[2]},{upper},{rhs}"
    return "integral", expression


def identify(rows):
    text = _plain(rows[0]["text"])
    tag = _PREFIX.fullmatch(text)
    kind, body = (ALIASES[tag[1].lower()], tag[2]) if tag else (None, text)
    if kind is None and (
        re.match(r"^d/dx\b", body)
        or (re.match(r"^(?:y|f\(x\))\s*=", body) and re.match(_DERIVATIVE + r"\s*=", _plain(rows[1]["text"])))
    ):
        kind = "derivative"
    if kind == "derivative":
        body = re.sub(r"^(?:(?:y|f\(x\))\s*=|d/dx)\s*", "", body)
    if kind == "limit" or (not kind and re.match(r"^lim\b|^lim_", body)):
        kind = "limit"
        lim = _LIMIT.fullmatch(body)
        body = f"{lim[1] or lim[2]},{lim[3]}" if lim else re.sub(r"^lim\s*", "", body)
    if kind in (None, "integral", "definite"):
        parsed = _integral(body)
        if parsed and kind in (None, parsed[0]):
            kind, body = parsed
    return kind, body.strip()


def answer_text(kind, value):
    text = _plain(value)
    label = {
        "derivative": _DERIVATIVE,
        "integral": r"F\(x\)",
        "determinant": r"det\s*\(A\)|\|A\|",
        "rank": r"(?:rank|r)\(A\)",
        "matmul": r"A\s*\*?\s*B",
        "inverse": r"A\^-1",
        "eigenvalues": r"λ|lambda",
    }.get(kind)
    if label:
        text = re.sub(r"^(?:" + label + r")\s*=\s*", "", text)
    return re.sub(r"^=\s*", "", text).strip()


def compute(kind, problem, answers):
    """One request per short-lived worker. Bound costs, including native symbolic routines."""
    if not problem or not answers or any(not a for a in answers):
        raise ValueError("请分行填写一道题的题目和作答。")
    if len(answers) > 10 or len(problem) > 160 or any(len(a) > 160 for a in answers):
        raise ValueError("每题最多核对 10 行作答，每行不超过 160 字。")
    if not _SLOTS.acquire(timeout=1):
        raise ValueError("正在验算其他题目，请稍后再试。")
    try:
        result = subprocess.run(
            [sys.executable, "-I", "-B", str(Path(__file__).with_name("ink_worker.py"))],
            input=json.dumps([kind, problem, answers]).encode("ascii"),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=_TIMEOUT,
            check=True,
            env={
                k: os.environ[k] for k in ("SystemRoot", "WINDIR", "TEMP", "TMP", "TMPDIR") if k in os.environ
            },
        )
        data = json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise ValueError(_COMPUTE_ERROR) from exc
    finally:
        _SLOTS.release()
    if "error" in data:
        raise ValueError(data["error"])
    if (
        len(data["checks"]) != len(answers)
        or len(data["answer_tex"]) != len(answers)
        or not all(type(c) is bool for c in data["checks"])
    ):
        raise ValueError(_COMPUTE_ERROR)
    return data


def university_review(output):
    """Check all rows against the task, locating errors by source row rather than by generated step."""
    rows = output["rows"]
    kind, problem = identify(rows)
    if kind is None:
        return None
    output["topic"] = TOPICS[kind]
    start = 1
    if kind == "derivative" and len(rows) >= 3:
        # A caption and a separate line showing the same original function may both
        # be transcribed. Preserve the source row, including its numbering and box.
        original = re.fullmatch(r"(?:y|f\(x\))\s*=\s*(.+)", _plain(rows[1]["text"]))
        if original:

            def notation(expr):
                return re.sub(r"(?<=[0-9)x])\s*\*?\s*(?=(?:sin|cos|tan|ln|log|exp)\()", "*", expr.strip())

            if notation(original[1]) != notation(problem):
                return dict(output, message="题目和第二行的原函数不一致，请先核对转录。")
            start = 2
    answers = [answer_text(kind, row["text"]) for row in rows[start:]]
    try:
        result = compute(kind, problem, answers)
    except ValueError as exc:
        return dict(output, message=str(exc))
    for row, tex in zip(rows, [result["problem_tex"]] * start + result["answer_tex"]):
        row["tex"] = tex
    shared = {key: result[key] for key in ("title", "hint", "explanation", "steps")}
    for index, ok in enumerate(result["checks"]):
        if not ok:
            detail = result.get("by_answer", {}).get(str(index), {})
            output["issues"].append(dict(line=start + index + 1, kind=kind, **(shared | detail)))
    if output["issues"]:
        message = f"{TOPICS[kind]}有 {len(output['issues'])} 处需要核对。"
        output.update(status="issues")
    else:
        message = f"{TOPICS[kind]}的作答与验算结果一致。"
        output.update(status="consistent", steps=result["steps"])
    if output["source"] == "vision":
        message += "请对照原稿核对识读。"
        if any(rows[i["line"] - 1]["box"] is None for i in output["issues"]):
            message += "未定位的步骤可手动定位。"
    return dict(output, message=message)


def variant(kind, seed, revision):
    """Return only the question and input format. Recompute the solution after submission."""
    n = 2 + seed[0] % 4 * 2 + revision % 2
    m = 1 + seed[1] % 4
    if kind == "derivative":
        return f"({n}*x+{m})^2", rf"\frac{{d}}{{dx}}({n}x+{m})^2", "输入导函数，乘号用 *"
    if kind == "limit":
        return f"x->0,sin({n}*x)/x", rf"\lim_{{x\to 0}}\frac{{\sin({n}x)}}{{x}}", "输入极限值"
    if kind == "integral":
        return f"{n}*x^2", rf"\int {n}x^2\,dx", "输入原函数，任意常数写 C"
    if kind == "definite":
        return f"0,1,{n}*x^2", rf"\int_0^1 {n}x^2\,dx", "输入积分值，可用分数"

    def matrix(*rows):
        return (
            "[" + ";".join(",".join(map(str, r)) for r in rows) + "]",
            r"\begin{pmatrix}" + r"\\".join("&".join(map(str, r)) for r in rows) + r"\end{pmatrix}",
        )

    square, tex = matrix([n, 1], [1, 1])
    hint = "矩阵按 [a,b;c,d] 填写"
    if kind == "determinant":
        return square, r"\det" + tex, "输入行列式的值"
    if kind == "inverse":
        return square, tex + "^{-1}", hint
    if kind == "matmul":
        right, right_tex = matrix([1, m], [0, 2])
        return f"{square}*{right}", tex + r"\," + right_tex, hint
    if kind == "rank":
        problem, tex = matrix([n, m], [2 * n, 2 * m + seed[2] % 2])
        return problem, r"\operatorname{rank}" + tex, "输入矩阵的秩"
    if kind == "system":
        return (
            f"[1,1,{n + m};1,-1,{n - m}]",
            rf"\begin{{cases}}x+y={n + m}\\x-y={n - m}\end{{cases}}",
            "输入 [x的值,y的值]",
        )
    if kind == "rref":
        problem, tex = matrix([1, 2, n], [0, 1, m])
        return problem, r"\operatorname{rref}" + tex, "按 [a,b,c;d,e,f] 填写"
    if kind == "eigenvalues":
        problem, tex = matrix([n, 1], [1, n])
        return problem, tex, "按 [a,b] 填写两个特征值"
    raise ValueError("暂未支持该题型。")
