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
                            ("欧姆", "Ω"), ("千欧", "kΩ"), ("纳法", "nF"), ("微秒", "μs"),
                            ("标准化阻抗", "归一化阻抗"), ("史密斯图", "阻抗圆图")):
        text = text.replace(symbol, literal)
    return re.sub(r"\s+", "", text)


def number(n):
    try:
        return str(Decimal(n).normalize())
    except InvalidOperation:
        return n


def quantities(prompt):
    """Preserve values, units and assigned roles while ignoring presentation order."""
    text = plain(prompt)
    text = re.sub(r"第\d+[题页]|[（(]\d+[)）]|[A-Za-z]_?\d+(?==)", "", text)
    pairs = re.findall(r"(?<![\d.])([+-]?\d+(?:\.\d+)?)((?:[kMmunpμ]?)(?:Ω|[FVAWHs]|Hz|m|%|°))", text)
    return tuple(sorted({(number(n), unit) for n, unit in pairs}))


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
    chart = has(r"圆图|smith(?:chart)?|电阻圆|电抗弧|圆弧|阻抗图|史密斯")
    if chart and has(r"推导|证明|推演|derive"):
        return "chart.derive", "circle_equation", "algebra", ["normalized"], "推导圆图关系"
    if chart and has(r"导纳|admittance"):
        return "admittance.read", "normalized_admittance", "chart", ["normalized"], "读导纳圆图"
    if has(r"往返|时域反射|回波|来回|反射波|双程|TDR|单程|测距|飞行时间") and has(r"位置|路程|测距|距离|故障点|断点|电缆|断线|长度|反射点"):
        one_way = has("单程") and not has("往返|回波|双程")
        conditions = ["one_way" if one_way else "round_trip"]
        if has("多个回波|多重|重叠|无法分辨"):
            conditions.append("ambiguous_echo")
        if has("速度未知|不知波速|缺少波速|只有驻波比|仅有驻波比"):
            conditions.append("missing_speed_or_time")
        return "echo.distance", "distance", "time_trace", conditions, "由传播时差定位"
    if has(r"判断.{0,7}匹配|能否匹配|是否.{0,3}匹配|一定匹配|达到匹配|完全匹配|匹配判据"):
        return "impedance.match", "matched", "complex", ["reference_plane"], "判断阻抗是否匹配"
    if has(r"驻波比|VSWR") and has(r"求.{0,8}驻波比|算.{0,8}驻波比|驻波比是|VSWR[=为?]"):
        return "wave.swr", "swr", "magnitude", ["passive"], "由反射幅度求驻波比"
    if has(r"(求|算|确定|推算).{0,6}(反射系数|Γ)"):
        return "wave.gamma", "reflection", "complex", ["reference_plane"], "求反射系数"
    if has(r"串联|并联|补偿|虚部") and has(r"补偿|抵消|电抗|消掉|消除|匹配|调谐"):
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
    if has("截止频率|转折频率"):
        return "rc.cutoff", "frequency", "algebra", ["first_order"], "求截止频率"
    if has(r"时间常数|时常数|τ") or (has(r"电阻|Ω") and has(r"电容|[nμp]F") and has(r"换算|单位|计算")):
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


def describe(prompt, context="", *, operation=None):
    skill, target, representation, conditions, label = operation or identify(prompt, context)
    family = digest([skill, target, representation, sorted(conditions)])
    text = plain(prompt)
    # A numerical exercise remains the same if its options were shuffled or
    # duplicate quantities are rephrased. Keep the requested quantity in the key.
    values = quantities(text)
    if len(values) >= 2:
        signature = values
    elif skill in ("impedance.read", "admittance.read"):
        coords = re.findall(r"[+-]?\d+(?:\.\d+)?", re.sub(r"第\d+[题页]", "", text))
        signature = [number(n) for n in coords] if len(coords) >= 2 else text
    else:
        signature = text
    return dict(skill_id=skill, target=target, representation=representation, conditions=list(conditions),
                label=label, family=family, variant=digest([family, signature]))
