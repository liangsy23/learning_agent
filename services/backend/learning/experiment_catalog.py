"""Versioned, bounded experiments. No expression in a request is evaluated."""

import math
from secrets import choice

from .learning_skills import describe, digest

VERSION = 1
CATALOG = {
    "impedance": {
        "title": "把虚部消掉，就一定匹配吗？",
        "decision": "选择串联补偿方向，再单独判断能否匹配。",
        "requires": [
            "impedance.read",
            "impedance.normalize",
            "wave.gamma",
            "wave.swr",
            "impedance.cancel",
            "impedance.match",
        ],
        "parameters": ["r", "x", "xs"],
        "fixed": "频率和参考面固定，实数参考阻抗 50 Ω，只串联一个理想电抗。",
        "basis": "Z = R + j(X + Xₛ)，Γ = (Z − Z₀)/(Z + Z₀)，驻波比 = (1 + |Γ|)/(1 − |Γ|)。",
        "counterexample": "电抗相消后，电阻仍可能与参考阻抗不同。",
        "minutes": 3,
        "version": VERSION,
        "hint": "把实部和虚部分开列出，再看串联的元件能改变哪一项。",
    },
    "echo": {
        "title": "从回波能定位一处断点吗？",
        "decision": "从可测信号反推不可见位置，再判断哪些条件不能省。",
        "requires": ["echo.distance", "echo.conditions", "wave.gamma", "wave.swr"],
        "parameters": ["speed", "delay_us"],
        "fixed": "均匀传输线，时间零点已校准，模拟中只有一个可分辨的反射点。",
        "basis": "距离 = 传播速度 × (回波时刻 − 发射时刻) ÷ 2。1 μs = 10⁻⁶ s。",
        "counterexample": "仅有单频驻波比没有往返时间，多处反射还可能混在一起。",
        "minutes": 4,
        "version": VERSION,
        "hint": "画出脉冲从端口出发，再返回同一端口的路径。注意时间单位。",
    },
}
CONDITIONS = {
    "speed": "已量到往返时差，但传播速度未知。",
    "swr": "只测了单频驻波比，没有时间波形。",
    "multiple": "多重回波重叠，无法分辨目标回波。",
}
MISSING = {"speed": "缺少传播速度", "time": "缺少往返时间", "echo": "无法识别目标回波"}


def bounded(value, low, high):
    if type(value) not in (int, float) or not low <= value <= high or not math.isfinite(value):
        raise ValueError(f"参数须在 {low} 至 {high} 之间")
    return value


def impedance(r, x, xs, z0=50, unit="Ω"):
    if unit != "Ω":
        raise ValueError("电阻和电抗须以 Ω 为单位")
    bounded(r, 0, 1e6)
    if 0 < r < 1e-12:
        raise ValueError("电阻过小，超出数值范围")
    bounded(x, -1e6, 1e6)
    bounded(xs, -1e6, 1e6)
    bounded(z0, 0.001, 1e6)
    z = complex(r, x + xs)
    gamma = (z - z0) / (z + z0)
    # Rationalized form remains finite for a small positive real part even
    # when IEEE floating point rounds the magnitude of Γ to one.
    swr = None if r == 0 else (abs(z + z0) + abs(z - z0)) ** 2 / (4 * r * z0)
    if swr is not None and not math.isfinite(swr):
        raise ValueError("电阻过小，超出数值范围")
    return dict(
        r=r,
        residual=z.imag,
        real=gamma.real,
        imag=gamma.imag,
        magnitude=min(abs(gamma), 1.0),
        matched=abs(gamma) <= 1e-8,
        total=r == 0,
        swr=max(1.0, swr) if swr is not None else None,
    )


def distance(speed, delay_us, mode="single", unit="μs"):
    if mode not in ("single", "swr", "multiple") or unit != "μs":
        raise ValueError("时差单位或回波类型有误")
    if speed is not None:
        bounded(speed, 1, 299792458)
    if delay_us is not None:
        bounded(delay_us, 1e-6, 1e6)
    if mode == "multiple":
        missing = "echo"
    elif mode == "swr" or delay_us is None:
        missing = "time"
    elif speed is None:
        missing = "speed"
    else:
        return dict(meters=speed * delay_us / 2e6, missing=None)
    return dict(meters=None, missing=missing, reason=MISSING[missing])


def create(kind):
    if kind == "impedance":
        return {"r": choice((25, 30, 40, 50, 65, 75, 90)), "x": choice((-1, 1)) * choice(range(10, 65, 5))}
    if kind == "echo":
        return {"speed": choice(range(150, 251, 10)) * 1000000, "delay_us": choice(range(3, 16)) / 10}
    raise ValueError("未知实验")


def unseen(kind, explored):
    """Choose after the sandbox closes. Do not repeat even a manually tried pair."""
    if not explored or kind not in CATALOG:
        raise ValueError("缺少初始实验")
    if kind == "impedance":
        seen = {(p["r"], p["x"]) for p in explored}
        groups = [
            [(r, x) for r in rs for x in range(-95, 96) if x and (r, x) not in seen]
            for rs in ((50,), tuple(r for r in range(10, 131, 5) if r != 50))
        ]
        if not any(groups):
            raise ValueError("已经试过这一版的所有条件")
        r, x = choice(choice([g for g in groups if g]))
        return dict(r=r, x=x)
    seen = {(p["speed"], round(p["delay_us"], 6)) for p in explored}
    options = [
        (v * 1000000, t / 100)
        for v in range(150, 251, 10)
        for t in range(20, 161, 5)
        if (v * 1000000, t / 100) not in seen
    ]
    if not options:
        raise ValueError("已经试过这一版的所有条件")
    speed, delay = choice(options)
    return dict(speed=speed, delay_us=delay)


def preflight(kind, case):
    if kind not in CATALOG or not isinstance(case, dict):
        raise ValueError("实验类型有误")
    if kind == "impedance" and set(case) == {"r", "x"}:
        r, x = bounded(case["r"], 1, 150), bounded(case["x"], -100, 100)
        if not x:
            raise ValueError("预测题需提供非零电抗")
        impedance(r, x, -x)
        return True
    if kind == "echo" and set(case) == {"speed", "delay_us"}:
        speed = bounded(case["speed"], 150000000, 250000000)
        delay = bounded(case["delay_us"], 0.2, 1.6)
        return distance(speed, delay)["meters"] is not None
    raise ValueError("实验参数不完整或含额外字段")


def verify(kind, seed, controls):
    """Exploration only. No score, skill or measured data is derived from these controls."""
    if kind == "impedance" and set(controls) == {"r", "x", "xs"}:
        r, x, xs = (
            bounded(controls["r"], 0, 150),
            bounded(controls["x"], -100, 100),
            bounded(controls["xs"], -100, 100),
        )
        return dict(r=r, x=x, xs=xs, before=impedance(r, x, 0), after=impedance(r, x, xs))
    if kind == "echo" and set(controls) in ({"position"}, {"position", "emit", "echo"}):
        speed = seed["speed"]
        position = bounded(controls["position"], 1, 210)
        delay = position * 2e6 / speed

        # The client draws these server-computed samples against the same
        # calibrated time axis used to translate a tap into a pair of cursors.
        def pulse(t):
            return round(math.exp(-((t / 0.035) ** 2)) + 0.7 * math.exp(-(((t - delay) / 0.04) ** 2)), 5)

        view = dict(
            speed=speed,
            position=position,
            delay_us=delay,
            min_us=-0.2,
            max_us=3,
            samples=[pulse(i / 100) for i in range(-20, 301)],
        )
        if "emit" in controls:
            emit = bounded(controls["emit"], -0.2, 3)
            echo = bounded(controls["echo"], -0.2, 3)
            measured = distance(speed, echo - emit)
            view.update(
                emit=emit,
                echo=echo,
                estimate=measured["meters"],
                on_peaks=abs(emit) <= 0.05 and abs(echo - delay) <= 0.05,
            )
        return view
    raise ValueError("请按实验的单位和范围输入参数")


def initial_controls(kind, seed):
    if kind == "impedance":
        return dict(**seed, xs=-seed["x"])
    return dict(position=distance(**seed)["meters"])


def result(prompt, response, correct, feedback, operation=None, *, values):
    fields = describe(prompt, operation=operation)
    fields["variant"] = digest([fields["family"], values])
    return dict(
        **fields, question=prompt, answer=response, correct=correct, feedback=feedback, version=VERSION
    )


def grade(kind, trial, answer):
    """Only grade independent decisions. A network design was never tested."""
    if kind == "impedance" and set(answer) == {"direction", "match"}:
        r, x = trial["r"], trial["x"]
        outcome = impedance(r, x, -x)
        labels = {"positive": "正电抗", "negative": "负电抗"}
        if (
            not isinstance(answer["direction"], str)
            or answer["direction"] not in labels
            or type(answer["match"]) is not bool
        ):
            raise ValueError("请选择方向和匹配判断")
        fitted = outcome["matched"]
        direction = "negative" if x > 0 else "positive"
        load = f"Z₀ = 50 Ω，负载 {r:g} {x:+g}j Ω。"
        return [
            result(
                load + "要抵消虚部，串联电抗选什么方向？",
                labels[answer["direction"]],
                direction == answer["direction"],
                f"串联电抗相加，需要 {labels[direction]}，Xₛ = {-x:g} Ω。",
                values=[r, x, 50],
            ),
            result(
                load + "完全抵消虚部后是否匹配？",
                "匹配" if answer["match"] else "不匹配",
                answer["match"] == fitted,
                f"剩下 {r:g} Ω，" + ("等于参考阻抗，匹配。" if fitted else "与 50 Ω 不同，仍不匹配。"),
                values=[r, x, 50],
            ),
        ]
    expected = {"meters", "missing"} if "condition" in trial else {"meters"}
    if kind != "echo" or set(answer) != expected:
        raise ValueError("答题字段有误")
    v, dt = trial["speed"], trial["delay_us"]
    d = distance(v, dt)["meters"]
    m = answer["meters"]
    if m is not None:
        bounded(m, 0, 1e6)
    rows = [
        result(
            f"单一反射点，传播速度 {v:g} m/s，往返时差 {dt:g} μs。断点距离为多少？",
            f"{m:g} m" if m is not None else "条件不足",
            m is not None and math.isclose(m, d, rel_tol=1e-5, abs_tol=0.05),
            f"往返要算两程。{v:g} × {dt:g} × 10⁻⁶ ÷ 2 = {d:g} m。",
            values=[v, dt],
        )
    ]
    if "condition" in trial:
        kind = trial["condition"]
        if not isinstance(answer["missing"], str) or answer["missing"] not in MISSING:
            raise ValueError("请指出缺失条件")
        value = distance(None if kind == "speed" else v, dt, "single" if kind == "speed" else kind)
        rows.append(
            result(
                CONDITIONS[kind] + "还缺哪项测距条件？",
                MISSING[answer["missing"]],
                answer["missing"] == value["missing"],
                value["reason"] + "，条件不足。",
                ("echo.conditions", "missing", "time_trace", [kind], "判断测距条件是否足够"),
                values=[kind],
            )
        )
    return rows
