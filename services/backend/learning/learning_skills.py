"""Small, conservative index of assessable operations, independent of file titles.

The key is an action with an object. A compatible representation and assumptions are
also needed to skip instruction. Unknown topics can be reviewed, never auto-skipped.
"""
import hashlib
import json
import re
import unicodedata
from decimal import Decimal, InvalidOperation


def digest(value):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode()).hexdigest()


def plain(value):
    text = unicodedata.normalize("NFKC", str(value or "")).replace("−", "-")
    text = re.sub(r"\\(?:mathrm|text|mathit|mathbf|operatorname)\{([^{}]*)\}", r"\1", text)
    for symbol, literal in ((r"\Omega", "Ω"), (r"\mu", "μ"), (r"\,", ""), (r"\ ", ""),
                            ("千欧姆", "kΩ"), ("欧姆", "Ω"), ("千欧", "kΩ"), ("纳法", "nF"),
                            ("微法", "μF"), ("微秒", "μs"),
                            ("标准化阻抗", "归一化阻抗"), ("史密斯图", "阻抗圆图")):
        text = text.replace(symbol, literal)
    return re.sub(r"\s+", "", text)


PREFIX = {"M": 6, "k": 3, "m": -3, "μ": -6, "n": -9, "p": -12}
VALUE = r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)"
QUANTITY = re.compile(rf"(?<![\d.])({VALUE}(?:[eE][+-]?\d{{1,3}})?)([kMmnμp]?)(Ω|Hz|[FVAWHs]|m/s|m|%|°|格)")
LOAD = re.compile(r"(\d+(?:\.\d+)?)([+-])(?:j(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)j)Ω", re.I)


def number(n, scale=0):
    try:
        return str(Decimal(str(n)).scaleb(scale).normalize())
    except InvalidOperation:
        return str(n)


def quantities(prompt):
    """Sort physical quantities after converting equivalent SI prefixes."""
    # Keep the exponent boundary before NFKC turns 10⁸ into the integer 108.
    raw = re.sub(r"10([⁺⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]{1,3})", r"10^\1", str(prompt or ""))
    text = re.sub(r"(?<=\d)[×x*]10\^\{?([+-]?\d{1,3})\}?", r"e\1", plain(raw))
    text = re.sub(r"第\d+[题页]|[（(]\d+[)）]|[A-Za-z]_?\d+(?==)", "", text)
    return tuple(sorted({(number(n, PREFIX.get(prefix, 0)), unit)
                         for n, prefix, unit in QUANTITY.findall(text)}))


def exercise_signature(prompt):
    """Compatibility for the early RC cards with no explicit requested quantity."""
    values = quantities(prompt)
    skill = identify(prompt)
    if len(values) >= 2:
        return (skill[1], values)
    return plain(prompt)


def identify(prompt, context=""):
    """Match the question first. A course or an objective alone never proves a skill."""
    s = plain(prompt)
    if not s:
        return ("unknown", "unknown", "unknown", [], "待核对的步骤")
    has = lambda pattern: re.search(pattern, s, re.I) is not None
    # A given quantity is not the task. Prefer a named goal to facts in the stem.
    goals = re.findall(r"(?:计算|求解?|确定|算出|推算)(?:其|该电路的?|电路的?)?"
                       r"(时间常数|时常数|截止频率|转折频率|电流|功率|传播速度|波速|往返时差)", s)
    goal = goals[-1] if goals else ""
    if goal in ("传播速度", "波速", "往返时差") and has(r"定位|往返|回波|测距|双程|反射点"):
        time = goal == "往返时差"
        return ("echo.time" if time else "echo.velocity", "delay" if time else "velocity",
                "time_trace", ["round_trip"], "求" + goal)
    if goal in ("电流", "功率"):
        # A transient or non-ohmic task cannot be skipped using a DC resistor check.
        if has(r"时间常数|时常数|非欧姆|交流|瞬态|暂态|二极管"):
            return "unknown", goal, "unknown", [], "求" + goal
        if goal == "电流":
            return "circuit.current", "current", "algebra", ["ohmic"], "求电流"
        return "circuit.power", "power", "algebra", ["ohmic"], "求功率"
    chart = has(r"圆图|smith(?:chart)?|电阻圆|电抗弧|圆弧|阻抗图|史密斯")
    if chart and has(r"推导|证明|推演|derive"):
        return "chart.derive", "circle_equation", "algebra", ["normalized"], "推导圆图关系"
    if chart and has(r"导纳|admittance"):
        return "admittance.read", "normalized_admittance", "chart", ["normalized"], "读导纳圆图"
    unmeasured = has(
        r"(?:未知|未给出?|没给出?|未提供|未测出?|不知|缺少?)(?:传播速度|波速)"
        r"|(?:传播速度|波速)(?:未知|未给出?|不详|不明|没给出?|缺失)"
        r"|(?:只|仅)(?:有|知道|给出?|测了)?(?:(?:单频)?(?:驻波比|VSWR)|(?:回波)?往返(?:时差|时间)|回波时延)"
    )
    if (has(r"往返|时域反射|回波|来回|反射波|双程|TDR|单程|测距|飞行时间") or unmeasured) and has(
            r"位置|路程|测距|距离|故障点|断点|电缆|断线|长度|反射点"):
        one_way = has("单程") and not has("往返|回波|双程")
        conditions = ["one_way" if one_way else "round_trip"]
        if has("多个回波|多重|重叠|无法分辨"):
            conditions.append("ambiguous_echo")
        if unmeasured or has("速度未知"):
            conditions.append("missing_speed_or_time")
        return "echo.distance", "distance", "time_trace", conditions, "由传播时差定位"
    # Both "match" and "compensation" also occur in unrelated subjects. An
    # operation needs electrical evidence in the question before it can count.
    electrical = has(r"阻抗|电抗|电纳|导纳|参考面|传输线|感抗|容抗|驻波比|反射系数|Ω|串联|并联|虚部")
    port = has("端口") and not has(r"TCP|UDP|网络|端口号|IP地址|协议")
    if (electrical or port) and has(r"判断.{0,7}匹配|能否匹配|是否.{0,3}匹配|一定匹配|达到匹配|完全匹配|匹配判据"):
        if has("并联|电纳|导纳"):
            return "admittance.match", "matched", "complex", ["parallel"], "判断导纳是否匹配"
        return "impedance.match", "matched", "complex", ["reference_plane"], "判断阻抗是否匹配"
    if has(r"驻波比|VSWR") and has(r"求.{0,8}驻波比|算.{0,8}驻波比|驻波比是|VSWR[=为?]"):
        return "wave.swr", "swr", "magnitude", ["passive"], "由反射幅度求驻波比"
    if has(r"(求|算|确定|推算).{0,6}(反射系数|Γ)"):
        return "wave.gamma", "reflection", "complex", ["reference_plane"], "求反射系数"
    if electrical and has(r"串联|并联|补偿|虚部") and has(r"补偿|抵消|电抗|消掉|消除|匹配|调谐"):
        if has("并联"):
            return "admittance.cancel", "susceptance", "complex", ["parallel"], "选择并联电纳"
        if not chart or not has("读|归一化"):
            return "impedance.cancel", "series_reactance", "complex", ["series"], "选择串联补偿方向"
    if chart and has(r"阻抗|电阻圆|电抗弧|归一化|读图|阻抗值|读出|读数"):
        if has(r"实际阻抗|未归一化|非归一化|还原为欧姆"):
            return "impedance.denormalize", "impedance", "chart", ["reference_impedance"], "还原实际阻抗"
        return "impedance.read", "normalized_impedance", "chart", ["normalized"], "从圆图读归一化阻抗"
    if has("归一化阻抗"):
        return "impedance.normalize", "normalized_impedance", "complex", ["reference_impedance"], "归一化阻抗"
    if goal not in ("时间常数", "时常数") and has("截止频率|转折频率"):
        return "rc.cutoff", "frequency", "algebra", ["first_order"], "求截止频率"
    if has(r"时间常数|时常数|τ") or (has(r"电阻|Ω") and has(r"电容|[nμp]F") and has(r"换算|单位|计算")):
        if has(r"电感|RL|LR"):
            return "rl.tau", "time_constant", "algebra", ["inductive"], "求电感电路时间常数"
        if has(r"热容|热阻|热导"):
            return "thermal.tau", "thermal_time", "algebra", ["lumped"], "求热时间常数"
        return "rc.tau", "time_constant", "algebra", ["rc"], "求电路时间常数"
    if has(r"求.{0,4}电流|电流多大|电流是"):
        return "circuit.current", "current", "algebra", ["ohmic"], "求电流"
    if has(r"求.{0,4}功率|功率多大|功率是"):
        return "circuit.power", "power", "algebra", ["ohmic"], "求功率"
    if has(r"标尺|放大倍数|刻度") and has("长度|尺寸"):
        return "scale.length", "length", "scale", ["calibrated"], "按标尺换算长度"
    # Unknown actions are deliberately narrow. A generic title, matching number or
    # instructor's objective must never merge unrelated questions.
    target = re.findall(r"(?:计算|求解|确定|读出|证明|求|判断)([\u4e00-\u9fff]{2,14})", s)
    target = target[-1] if target else ""
    label = target or "待核对的步骤"
    return "unknown", target or "unknown", "unknown", [], label


def variant_key(skill, family, prompt, *, point=None):
    """Share a condition key across questions, blind checks and practicals."""
    text = re.sub(r"第\d+[题页]", "", plain(prompt))
    values = quantities(prompt)
    if skill in ("impedance.read", "admittance.read"):
        if point is None:
            r = re.search(rf"(?:电阻圆|电导圆|实部|[rRgG])[为是=:]*({VALUE})", text)
            x = re.search(rf"(?:电抗弧|电纳弧|虚部|[xXbB])[为是=:]*({VALUE})", text)
            if r and x:
                point = [r[1], x[1]]
        # Do not let word order define a second success. If axes are unlabeled
        # only an actual change in the numbers can count as a different case.
        if point is not None:
            signature = ("point", *(number(n) for n in point))
        else:
            coords = re.findall(VALUE, text)
            signature = sorted(number(n) for n in coords) if len(coords) >= 2 else ("unverified_point",)
    elif skill in ("impedance.cancel", "impedance.match") and (load := LOAD.search(text)):
        # R ± jX and R ± Xj describe the same load. Never lose the sign or
        # mistake the load's resistance for the reference impedance.
        ref = re.search(rf"(?:Z_?0|参考阻抗)[=:为是]*({VALUE})Ω", text, re.I)
        signature = ("load", number(load[1]), number(load[2] + (load[3] or load[4])),
                     number(ref[1]) if ref and skill == "impedance.match" else None)
    elif len(values) >= 2:
        signature = values
    else:
        signature = text
    return digest([family, signature])


def describe(prompt, context="", *, operation=None):
    skill, target, representation, conditions, label = operation or identify(prompt, context)
    family = digest([skill, target, representation, sorted(conditions)])
    return dict(skill_id=skill, target=target, representation=representation, conditions=list(conditions),
                label=label, family=family, variant=variant_key(skill, family, prompt))
