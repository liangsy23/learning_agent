"""Conservative verification for transcribed one-variable integer equations."""
from fractions import Fraction
import re


def linear_steps(text):
    """Only accept a complete, unambiguous sequence. Never evaluate model text as code."""
    lines = []
    variable = None
    for row in text.strip().splitlines():
        expr = re.sub(r"[\s$`]", "", row).replace("−", "-").replace("＝", "=")
        if not expr:
            continue
        m = re.fullmatch(r"(-?\d{0,7})([a-zA-Z])([+-]\d{1,7})?=(-?\d{1,7})([+-]\d{1,7})?", expr)
        if not m or (variable and variable != m[2]):
            return []
        variable = m[2]
        coefficient = int(m[1] + "1" if m[1] in ("", "-") else m[1])
        if not coefficient:
            return []
        offset, rhs = int(m[3] or 0), int(m[4])+int(m[5] or 0)
        lines.append((expr, Fraction(rhs-offset, coefficient), coefficient, offset, rhs))
    return lines


def verify_transcript(answer, level):
    transcript, sep, _ = answer.partition("【反馈】")
    if not sep or "【识读】" not in transcript:
        return answer, False
    transcript = transcript.split("【识读】", 1)[1].strip()
    lines = linear_steps(transcript)
    if len(lines) < 2:
        return answer, False
    _, target, coefficient, offset, rhs = lines[0]
    wrong = next((i for i, row in enumerate(lines) if row[1] != target), None)
    display = "我读到的步骤\n\n" + "\n\n".join(f"${row[0]}$" for row in lines)
    if wrong is None:
        if level == "只给提示":
            conclusion = "把最后一行的值代回第一行，两边是否相等？"
        elif level == "检查思路":
            conclusion = "各行方程的解一致，变换方向正确。"
        elif level == "指出疑点":
            conclusion = "暂未发现等式间的矛盾。请重点对照原题的系数和正负号。"
        elif level == "补一步":
            conclusion = f"补一步验算：把末行的解代入首行左边，写成 ${coefficient} × ({target}) + ({offset})$，再与右边比较。"
        else:
            conclusion = f"各行方程的解一致。把 ${target}$ 代回首行，左边为 ${rhs}$，与右边相等。"
    else:
        _, candidate, *_ = lines[wrong]
        conclusion = f"第 {wrong+1} 行与第 1 行不一致。"
        if level == "只给提示":
            conclusion = "试着把最后一行得到的值代回第一行，两边还相等吗？"
        elif level == "指出疑点":
            conclusion = f"请重点核对第 {wrong} 行到第 {wrong+1} 行的变换。"
        elif level == "检查思路":
            conclusion += f"把这一行的解代回首行，左边为 ${coefficient*candidate+offset}$，右边为 ${rhs}$。"
        elif level == "补一步":
            symbol = re.search(r"[a-zA-Z]", lines[0][0])[0]
            conclusion += f"回到首行，两边同时减去常数项：${coefficient}{symbol}={rhs}-({offset})$。请继续计算。"
        else:
            conclusion += (f"把 ${candidate}$ 代回第一行，左边为 ${coefficient*candidate+offset}$，右边为 ${rhs}$。"
                           f"\n\n从首行移项并除以未知数的系数，得到 $( {rhs} - ({offset}) ) / ({coefficient}) = {target}$。"
                           f"代回核对，两边均为 ${rhs}$。")
    return display + "\n\n**算术复核**　" + conclusion, True


def corrected_steps(answer, edits, level):
    """Use a correction only for an exact, single occurrence in this transcription."""
    raw, marker, _ = answer.partition("【反馈】")
    if not marker or "【识读】" not in raw:
        return answer, False
    rows = linear_steps(raw.split("【识读】", 1)[1])
    if len(rows) < 2:
        return answer, False
    lines = [r[0] for r in rows]
    used = set()
    for edit in edits:
        if edit["kind"] != "公式识别" or edit["original"] in used:
            continue
        used.add(edit["original"])
        def formula(text):
            match = re.findall(r"(?<![A-Za-z0-9.])(?:-?\d*)[A-Za-z](?:[+-]\d+)?=-?\d+(?:[+-]\d+)?(?![\d./*])",
                               re.sub(r"\s", "", text).replace("−", "-").replace("＝", "="))
            return match[0] if len(match) == 1 else None
        old, new = formula(edit["original"]), formula(edit["revision"])
        if not old or not new or old == new or lines.count(old) != 1:
            continue
        lines[lines.index(old)] = new
        final, verified = verify_transcript("【识读】" + "\n".join(lines) + "【反馈】", level)
        if verified:
            return f"原图记录为 ${old}$，个人订正为 ${new}$。\n\n" + final.replace("我读到的步骤", "按订正稿复核"), True
    return answer, False


def linear_variant(previous):
    """Vary the right side by a multiple of the coefficient to change the solution."""
    import random
    match = re.search(r"(?:我读到的步骤|按订正稿复核)\s*\$([^$]+)\$", previous)
    rows = linear_steps(match[1]) if match else []
    if not rows or rows[0][1].denominator != 1:
        return ""
    expr, _, a, _, rhs = rows[0]
    options = [rhs + a*d for d in range(2,10) if abs(rhs+a*d)<10_000_000]
    if not options:
        return ""
    return f"解方程：{expr.split('=')[0]}={random.choice(options)}"


def grade_attempt(task, student):
    # Accept only a single linear equation and one explicit final value.
    question = re.sub(r"^(?:请)?(?:解(?:下列|这个)?方程|求解)[：:\s]*", "", task.strip()).rstrip("。？?")
    parsed = linear_steps(question)
    student = student.rsplit("我的最终答案：", 1)[-1]
    answers = re.findall(r"([A-Za-z])\s*[=＝]\s*(-?\d{1,8})(?![\d./+\-])(?=\s*(?:$|[，。；,;]))", student)
    if len(parsed) != 1 or len(answers) != 1:
        return "待核对", ""
    expr, target, a, b, rhs = parsed[0]
    name, n = answers[0]
    if name not in expr:
        return "待核对", ""
    value = int(n)
    if value != target:
        return "需再练", f"代入 ${expr}$，左边为 ${a*value+b}$，右边为 ${rhs}$。请检查移项或计算。"
    return "数值通过", f"把 ${name}={value}$ 代入 ${expr}$，两边都等于 ${rhs}$。数值核对通过。"
