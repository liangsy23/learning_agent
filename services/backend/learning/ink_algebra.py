"""Exact, bounded checks for handwritten linear algebra. No evaluation of model-supplied code."""

import re
from fractions import Fraction as Q
from math import isqrt, lcm, prod

TOPICS = {
    "determinant": ("行列式展开", "沿第一行展开时，代数余子式的符号从正号开始交替。"),
    "matmul": ("矩阵乘法", "取左矩阵的一行、右矩阵的一列，对应相乘后求和。"),
    "inverse": ("逆矩阵", "把单位矩阵补在右侧，对增广矩阵的整行做相同变换。"),
    "rank": ("矩阵的秩", "先化成阶梯形，再数非零行。"),
    "system": ("线性方程组", "化简时别漏掉等号右边的常数列。"),
    "rref": ("行最简形", "主元应为 1，主元所在列的其他元素应为 0。"),
    "eigenvalues": ("矩阵的特征值", "先列特征方程，再用迹和行列式核对各根的和与积。"),
}


def _text(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 1024:
        raise ValueError("每行请填写 1 至 1024 个字符。")
    return value.strip().translate(str.maketrans("，；［］＝−－＋×｜", ",;[]=--+*|"))


def _number(token):
    token = token.strip()
    pair = re.fullmatch(r"([+-]?[0-9]{1,12})\s*/\s*([+-]?[0-9]{1,12})", token)
    if pair is None:
        # The handwriting dispatcher normalizes a simple TeX fraction this way.
        pair = re.fullmatch(r"([+-]?)\(\(([+-]?[0-9]{1,12})\)/\(([+-]?[0-9]{1,12})\)\)", token)
        if pair and int(pair[3]):
            return (-1 if pair[1] == "-" else 1) * Q(int(pair[2]), int(pair[3]))
    elif int(pair[2]):
        return Q(int(pair[1]), int(pair[2]))
    if re.fullmatch(r"[+-]?(?:[0-9]{1,12}(?:\.[0-9]{1,12})?|\.[0-9]{1,12})", token):
        return Q(token)
    raise ValueError("请用整数、有限小数或分母非零的分数，每个数字部分最多 12 位。")


def _matrix(text, *, split=None, system=False, width=4):
    text = text.strip()
    if not (text.startswith("[") and text.endswith("]")):
        raise ValueError("矩阵请写成 [1,2;3,4] 或 [[1,2],[3,4]]。")
    body = text[1:-1].strip()
    if body.startswith("[") and body.endswith("]"):
        lines = re.split(r"\]\s*[,;]\s*\[", body[1:-1])
    else:
        lines = body.split(";")
    if not 1 <= len(lines) <= 4:
        raise ValueError("目前最多核对 4 行矩阵。")
    result = []
    for line in lines:
        cells = line.replace("|", ",").split(",")
        if "|" in line:
            bar = len(line.partition("|")[0].split(","))
            if line.count("|") != 1 or bar != (len(cells) - 1 if system else split):
                raise ValueError("请检查增广矩阵的分隔线位置。")
        if len(cells) > width or (result and len(cells) != len(result[0])):
            raise ValueError("请核对矩阵列数，每行长度须一致，原矩阵最多 4 列。")
        result.append([_number(cell) for cell in cells])
    return result


def _tex(x):
    if x.denominator == 1:
        return str(x.numerator)
    return ("-" if x < 0 else "") + rf"\frac{{{abs(x.numerator)}}}{{{x.denominator}}}"


def _factor(x):
    return f"({_tex(x)})" if x < 0 else _tex(x)


def _show(matrix, split=None):
    body = r"\\".join("&".join(_tex(x) for x in row) for row in matrix)
    if split:
        columns = "c" * split + "|" + "c" * (len(matrix[0]) - split)
        return r"\left[\begin{array}{" + columns + "}" + body + r"\end{array}\right]"
    return r"\begin{bmatrix}" + body + r"\end{bmatrix}"


def _step(heading, label, formula, working="", *, key=False):
    data = {"heading": heading, "label": label, "formula": formula}
    if working:
        data["working"] = working
    if key:
        data["emphasis"] = True
    return data


def _identity(n):
    return [[Q(i == j) for j in range(n)] for i in range(n)]


def _transpose(a):
    return [list(col) for col in zip(*a)]


def _multiply(a, b):
    if len(a[0]) != len(b):
        raise ValueError("左矩阵列数与右矩阵行数必须相同。")
    columns = _transpose(b)
    return [[sum(x * y for x, y in zip(row, column)) for column in columns] for row in a]


def _minor(a, j):
    return [row[:j] + row[j + 1 :] for row in a[1:]]


def _det(a):
    if len(a) == 1:
        return a[0][0]
    return sum((-1) ** j * x * _det(_minor(a, j)) for j, x in enumerate(a[0]))


def _reduce(a, width=None, *, split=None, steps=None):
    """Gauss-Jordan with optional extra columns carrying the row transform."""
    rows = [row[:] for row in a]
    pivots = []
    for column in range(width or len(rows[0])):
        i = len(pivots)
        pivot = next((j for j in range(i, len(rows)) if rows[j][column]), None)
        if pivot is None:
            continue
        pivots.append(column)
        ops = []
        label = f"R_{i + 1}"
        if pivot != i:
            rows[pivot], rows[i] = rows[i], rows[pivot]
            ops.append(rf"{label}\leftrightarrow R_{pivot + 1}")
        value = rows[i][column]
        if value != 1:
            rows[i] = [x / value for x in rows[i]]
            ops.append(rf"{label}\gets {label}\div {_factor(value)}")
        for j, row in enumerate(rows):
            factor = row[column]
            if j == i or not factor:
                continue
            rows[j] = [x - factor * y for x, y in zip(row, rows[i])]
            sign = "-" if factor > 0 else "+"
            scale = "" if abs(factor) == 1 else _tex(abs(factor))
            ops.append(rf"R_{j + 1}\gets R_{j + 1}{sign}{scale}{label}")
        if steps is not None and ops:
            visible = rows if split == width else [row[:width] for row in rows]
            working = r"\begin{gathered}" + r"\\".join(ops) + r"\end{gathered}"
            steps.append(
                _step(
                    f"化简第 {column + 1} 列",
                    f"以第 {i + 1} 行为主元行，按顺序做行变换。",
                    _show(visible, split),
                    working,
                )
            )
    return rows, pivots


def _determinant(a, answers, out):
    n = len(a)
    det = _det(a)
    steps = out["steps"]
    out["problem_tex"] = r"\det " + _show(a)
    for raw in answers:
        try:
            value = _number(raw)
            tex = _tex(value)
        except ValueError:
            # Handwritten expansions such as 1·4-2·3 are legitimate intermediate
            # answers. Reuse the limited grammar, with no names or powers allowed.
            if not re.fullmatch(r"[0-9+*/.()·\s-]{1,100}", raw):
                raise
            from .ink_expression import parse

            expression = parse(raw)
            if expression.value.is_Rational is not True:
                raise ValueError("请写出数值展开式或行列式的值。")
            value = Q(int(expression.value.p), int(expression.value.q))
            tex = expression.tex
        out["answer_tex"].append(tex)
        out["checks"].append(value == det)
    if n > 1:
        minors = [_det(_minor(a, j)) for j in range(n)]
        working = r",\quad ".join(f"M_{{1{j + 1}}}={_tex(m)}" for j, m in enumerate(minors))
        terms = "".join(
            ("-" if j % 2 else "+" if j else "") + _factor(x) + r"\cdot " + _factor(m)
            for j, (x, m) in enumerate(zip(a[0], minors))
        )
        steps.append(_step("沿第一行展开", "先求余子式，再按列号交替取正负号。", r"\det A=" + terms, working))
    steps.append(
        _step(
            "计算行列式",
            "一阶行列式就是这个元素。" if n == 1 else "合并各项，保留运算符号。",
            r"\det A=" + _tex(det),
            key=True,
        )
    )
    if n > 1:
        # A second expansion down the first column uses independent minors.
        transposed = _transpose(a)
        terms = [(-1) ** j * x * _det(_minor(transposed, j)) for j, x in enumerate(transposed[0])]
        steps.append(
            _step(
                "换列验算",
                "沿第一列展开，比较带符号的各项之和。",
                "+".join(map(_factor, terms)) + "=" + _tex(sum(terms)),
            )
        )
    out["explanation"] = f"沿第一行展开得到的行列式为 {det}。"


def _product(a, b, answers, out):
    c = _multiply(a, b)
    out["problem_tex"] = _show(a) + r"\," + _show(b)
    verification = _step(
        "转置验算",
        "把两个转置矩阵按相反次序相乘。",
        r"B^{\mathsf{T}}A^{\mathsf{T}}="
        + _show(_multiply(_transpose(b), _transpose(a)))
        + r"=(AB)^{\mathsf{T}}",
    )
    product = _step("写出乘积", f"结果有 {len(c)} 行、{len(c[0])} 列。", "AB=" + _show(c), key=True)

    def detail(i, j):
        label = f"取左矩阵第 {i + 1} 行与右矩阵第 {j + 1} 列，对应相乘后求和。"
        terms = "+".join(_factor(x) + r"\cdot " + _factor(row[j]) for x, row in zip(a[i], b))
        step = _step("核对行与列", label, f"c_{{{i + 1}{j + 1}}}={terms}={_tex(c[i][j])}")
        return {
            "hint": f"先核对第 {i + 1} 行第 {j + 1} 列。这一项应该用哪一行乘哪一列？",
            "steps": [step, product, verification],
            "explanation": f"第 {i + 1} 行第 {j + 1} 列应为 {c[i][j]}。",
        }

    details = {}
    for index, raw in enumerate(answers):
        answer = _matrix(raw)
        _same_size(answer, c)
        out["answer_tex"].append(_show(answer))
        out["checks"].append(answer == c)
        if answer != c:
            mismatch = next(
                (i, j) for i, row in enumerate(c) for j, val in enumerate(row) if answer[i][j] != val
            )
            details[str(index)] = detail(*mismatch)
    out.update(next(iter(details.values())) if details else detail(0, 0))
    out["by_answer"] = details


def _same_size(a, b):
    if len(a) != len(b) or len(a[0]) != len(b[0]):
        raise ValueError("请核对结果矩阵或中间矩阵的行列数。")


def _vector(raw, n, *, named=False):
    if named and "=" in raw:
        variables = ("x", "y", "z", "w")[:n]
        numbered = tuple(f"x{i + 1}" for i in range(n))
        by_name = {}
        for part in raw.split(","):
            match = re.fullmatch(r"\s*([xyzw]|x_?[1-4])\s*=\s*(.+)", part)
            if not match or (name := match[1].replace("_", "")) in by_name:
                raise ValueError("请为每个未知数写一个数值，如 x=2,y=1。")
            by_name[name] = _number(match[2])
        for names in (variables, numbered):
            if set(names) == set(by_name):
                return [by_name[name] for name in names]
    elif raw.startswith("["):
        matrix = _matrix(raw)
        if len(matrix) == 1 and len(matrix[0]) == n:
            return matrix[0]
        if len(matrix) == n and len(matrix[0]) == 1:
            return [row[0] for row in matrix]
    raise ValueError(f"请按顺序写出 {n} 个数值，例如 [1,2]。")


def _cubic_root(a, trace, det, steps):
    # Scale to an integer matrix. Any rational root of its monic polynomial
    # is integral and bounded in magnitude by the maximum absolute row sum.
    scale = lcm(*(x.denominator for row in a for x in row))
    bound = max(sum(abs(x) for x in row) for row in a) * scale
    if bound > 1024:
        raise ValueError("三阶矩阵的数字或分母过大，暂时无法可靠核对特征值。")
    c = sum(a[i][i] * a[j][j] - a[i][j] * a[j][i] for i in range(3) for j in range(i))
    t, u, d = int(trace * scale), int(c * scale**2), int(det * scale**3)
    root = next((Q(k, scale) for k in range(-int(bound), int(bound) + 1) if ((k - t) * k + u) * k == d), None)
    if root is None:
        raise ValueError("特征方程没有有理根，暂不核对近似值。")
    steps.append(
        _step(
            "列三次特征方程",
            "二次项系数是迹的相反数，一次项系数是三个二阶主子式之和。",
            rf"\lambda^3-({_tex(trace)})\lambda^2+({_tex(c)})\lambda-({_tex(det)})=0",
        )
    )
    total = trace - root
    pair = c - root * total
    steps.append(
        _step(
            "提取一次因子",
            "代入有理根检验，再将三次多项式降为二次。",
            rf"(\lambda-{_factor(root)})(\lambda^2-({_tex(total)})\lambda+({_tex(pair)}))=0",
            rf"\lambda_1={_tex(root)},\quad \det(\lambda_1 I-A)=0",
        )
    )
    return root, total, pair


def _eigenvalues(a, answers, out):
    n = len(a)
    trace = sum(a[i][i] for i in range(n))
    det = _det(a)
    out["problem_tex"] = "A=" + _show(a)
    triangular = any(
        all(not x for row_idx, row in enumerate(m) for x in row[:row_idx]) for m in (a, _transpose(a))
    )
    if n != 2 and triangular:
        values = [row[i] for i, row in enumerate(a)]
        factors = "".join(rf"(\lambda-{_factor(v)})" for v in values)
        out["steps"].append(_step("列特征方程", "三角矩阵的特征多项式等于各个对角因子的乘积。", factors + "=0"))
    else:
        if n == 2:
            values, total, pair = [], trace, det
            out["steps"].append(
                _step(
                    "列特征方程",
                    "用矩阵的迹和行列式写出二次方程。",
                    rf"\lambda^2-({_tex(trace)})\lambda+({_tex(det)})=0",
                    rf"\operatorname{{tr}}A={_tex(trace)},\quad \det A={_tex(det)}",
                )
            )
        elif n == 3:
            first, total, pair = _cubic_root(a, trace, det, out["steps"])
            values = [first]
        else:
            raise ValueError("四阶矩阵目前只支持三角矩阵的特征值。")
        discriminant = total**2 - 4 * pair
        if discriminant < 0:
            raise ValueError("本题有复特征值，目前只能核对有理数特征值。")
        root = Q(isqrt(discriminant.numerator), isqrt(discriminant.denominator))
        if root**2 != discriminant:
            raise ValueError("本题有无理特征值，请勿用近似值判分。")
        values.extend([(total - root) / 2, (total + root) / 2])
        out["steps"].append(
            _step(
                "计算判别式",
                "用精确分数开方。",
                rf"\lambda_{{{n - 1},{n}}}=\frac{{{_tex(total)}\pm {_tex(root)}}}{{2}}",
                rf"\Delta=({_tex(total)})^2-4\cdot {_factor(pair)}={_tex(discriminant)}",
            )
        )
    for raw in answers:
        submitted = _vector(raw, n)
        out["answer_tex"].append(_show([submitted]))
        out["checks"].append(sorted(submitted) == sorted(values))
    roots = r",\quad ".join(rf"\lambda_{i + 1}={_tex(x)}" for i, x in enumerate(values))
    out["steps"].append(_step("写出特征值", "重根按代数重数列出，顺序不限。", roots, key=True))
    out["steps"].append(
        _step(
            "核对和与积",
            "根的和等于迹，积等于行列式。",
            rf"\sum_i\lambda_i={_tex(sum(values))}=\operatorname{{tr}} A,\quad\prod_i\lambda_i={_tex(prod(values))}=\det A",
        )
    )
    out["explanation"] = f"按代数重数计算，共有 {n} 个特征值。"


def _system_result(a, reduced, pivots, out):
    cols = len(a[0]) - 1
    rank = sum(p < cols for p in pivots)
    if rank < len(pivots):
        result = "无解"
        label = "增广列也有主元，出现了矛盾行。"
        formula = r"0=1\ \Longrightarrow\ S=\varnothing"
    elif rank < cols:
        result = "无穷多解"
        label = f"没有矛盾行，且有 {cols - rank} 个自由变量，方程组有无穷多解。"
        formula = rf"\operatorname{{rank}}A=\operatorname{{rank}}[A\mid b]={rank}<{cols}"
    else:
        result = [row[-1] for row in reduced[:cols]]
        label = "每个未知数都有主元，且没有矛盾行。"
        formula = r"\mathbf{x}=" + _show(_transpose([result]))
    out["steps"].append(_step("判断解的情况", label, formula, key=True))
    out["explanation"] = label
    return result


def _final(kind, raw, expected, n):
    if kind == "rank":
        answer = _number(raw)
        return _tex(answer), answer == expected
    if kind == "system":
        for result, names in (
            ("无解", ("无解", "∅", "空集")),
            ("无穷多解", ("无穷多解", "无限多解", "无数解", "无穷多个解")),
        ):
            if raw in names:
                return r"\text{" + result + "}", expected == result
        answer = _vector(raw, n, named=True)
        if expected == "无穷多解":
            raise ValueError("含自由变量的通解暂不判分，如只判断解的情况，请填写“无穷多解”。")
        return r"\mathbf{x}=" + _show(_transpose([answer])), answer == expected
    if kind == "inverse" and raw in ("不可逆", "无逆矩阵", "逆矩阵不存在", "不存在"):
        return r"\text{不可逆}", expected is None
    answer = _matrix(raw)
    _same_size(answer, expected if expected is not None else _identity(n))
    return _show(answer), answer == expected


def _elimination(kind, a, answers, out):
    steps = out["steps"]
    m, width = len(a), len(a[0])
    inverse, system = kind == "inverse", kind == "system"
    n = width - 1 if system else width
    if not n:
        raise ValueError("方程组请用增广矩阵，每行末尾要有常数项。")
    split = n if inverse or system else None
    out["problem_tex"] = (r"[A\mid b]=" if system else "A=") + _show(a, n if system else None)
    # Carry an identity matrix through the same operations for verification.
    augmented = [row + unit for row, unit in zip(a, _identity(m))]
    if inverse:
        steps.append(_step("构造增广矩阵", "在原矩阵右边补上同阶单位矩阵。", _show(augmented, n)))
    full, pivots = _reduce(augmented, width, split=split, steps=steps)
    reduced, transform = [row[:width] for row in full], [row[width:] for row in full]
    if inverse:
        expected = transform if len(pivots) == n else None
        if expected is None:
            out["explanation"] = "左侧主元数小于矩阵阶数，不能化为单位矩阵，原矩阵不可逆。"
            steps.append(
                _step("检查主元", out["explanation"], rf"\operatorname{{rank}}A={len(pivots)}<{n}", key=True)
            )
            steps.append(_step("用行列式复核", "行列式为零，原矩阵不可逆。", r"\det A=" + _tex(_det(a))))
        else:
            out["explanation"] = "左侧化为单位矩阵后，右侧就是逆矩阵。"
            steps.append(_step("读出逆矩阵", out["explanation"], r"A^{-1}=" + _show(expected), key=True))
            steps.append(
                _step(
                    "乘回原矩阵",
                    "检查乘积是否为单位矩阵。",
                    r"AA^{-1}=" + _show(_multiply(a, transform)) + f"=I_{n}",
                )
            )
    else:
        if system:
            expected = _system_result(a, reduced, pivots, out)
        elif kind == "rank":
            expected = len(pivots)
            out["explanation"] = f"化简后共有 {expected} 个主元，矩阵的秩为 {expected}。"
            steps.append(_step("数主元", out["explanation"], rf"\operatorname{{rank}}A={expected}", key=True))
        else:
            expected = reduced
            out["explanation"] = "检查每个主元是否为 1、主元列的其他元素是否为 0，零行应置于底部。"
            steps.append(_step("写出行最简形", out["explanation"], "R=" + _show(reduced), key=True))
        if system and isinstance(expected, list):
            result = _multiply([row[:-1] for row in a], _transpose([expected]))
            steps.append(
                _step(
                    "代回原方程组",
                    "左侧乘积应与原增广矩阵的常数列相等。",
                    r"A\mathbf{x}=" + _show(result) + "=b",
                )
            )
        else:
            left = r"E[A\mid b]=" if system else "EA="
            steps.append(
                _step(
                    "核对行变换",
                    "对单位矩阵做相同行变换得到 E，左乘原矩阵验算。",
                    left + _show(_multiply(transform, a), split),
                    "E=" + _show(transform),
                )
            )

    # Compare intermediate rows to the *original* row space, including every
    # augmented column. Equal ranks or an unchanged left half aren't sufficient.
    original = augmented if inverse else a
    canonical = _reduce(original)[0] if inverse else reduced
    default_explanation = out["explanation"]
    out["by_answer"] = {}
    for pos, raw in enumerate(answers):
        last = pos == len(answers) - 1
        if raw.startswith("[") and (kind != "rref" or not last):
            candidate = _matrix(raw, split=split, width=len(original[0]))
            if kind in ("rank", "rref") or len(candidate[0]) == len(original[0]):
                _same_size(candidate, original)
                if last:
                    raise ValueError("最后一行仍是中间矩阵，请补写题目要求的最终答案。")
                ok = _reduce(candidate)[0] == canonical
                out["answer_tex"].append(_show(candidate, split))
                out["checks"].append(ok)
                if not ok:
                    why = "中间矩阵与起始矩阵不行等价，请检查是否对整行做了相同变换。"
                    out["by_answer"][str(pos)] = {"title": "核对行变换", "hint": why, "explanation": why}
                    out["explanation"] = why
                continue
        tex, ok = _final(kind, raw, expected, n)
        out["answer_tex"].append(tex)
        out["checks"].append(ok)
        if not ok:
            out["by_answer"][str(pos)] = {"explanation": default_explanation}


def check(kind: str, problem: str, answers: list[str]) -> dict:
    """Check small rational matrices. TeX uses only validated numbers and fixed symbols."""
    if not isinstance(kind, str) or kind not in TOPICS:
        raise ValueError("暂不支持这种线性代数题型。")
    if not isinstance(answers, list) or not 1 <= len(answers) <= 32:
        raise ValueError("请提交 1 至 32 行答案，最后一行写最终结果。")
    problem = _text(problem)
    answers = [_text(value) for value in answers]
    if sum(map(len, answers)) > 4096:
        raise ValueError("答案过长，请分题提交。")
    title, hint = TOPICS[kind]
    out = {"title": title, "hint": hint, "steps": [], "checks": [], "answer_tex": []}
    if kind == "matmul":
        if problem.count("*") != 1:
            raise ValueError("请用星号连接两个矩阵。")
        left, right = problem.split("*")
        _product(_matrix(left), _matrix(right), answers, out)
    else:
        a = _matrix(problem, system=kind == "system", width=5 if kind == "system" else 4)
        if kind in ("determinant", "inverse", "eigenvalues") and len(a) != len(a[0]):
            raise ValueError("这类问题需要方阵。")
        if kind == "determinant":
            _determinant(a, answers, out)
        elif kind == "eigenvalues":
            _eigenvalues(a, answers, out)
        else:
            _elimination(kind, a, answers, out)
    return out
