"""Lossless transmission line. A submitted trial is a snapshot, never a live pointer."""
import cmath
import math
import re
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from .agent_schema import messages


class Parameters(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    z0: float = Field(ge=1, le=2000, strict=True)
    r: float = Field(ge=0, le=5000, strict=True)
    x: float = Field(ge=-5000, le=5000, strict=True)
    length: float = Field(ge=0, le=1, strict=True)


class Observation(Parameters):
    message_id: UUID


def validate(db, conversation_id, state):
    original = db.scalar(select(messages.c.data).where(
        messages.c.conversation_id == str(conversation_id), messages.c.id == str(state.message_id),
        messages.c.role == "assistant"))
    if not (original or {}).get("line_plot"):
        raise HTTPException(422, "这张图不在当前对话里，请回到原图再试。")


def number(n):
    return 0 if abs(n) < 1e-8 else float(f"{n:.9g}")


def reading(params):
    z0 = params["z0"]
    load = complex(params["r"], params["x"])
    gamma = (load - z0) / (load + z0)
    at_input = gamma * cmath.exp(-4j * math.pi * params["length"])
    if abs(1-at_input) < 1e-10:
        return "开路，阻抗趋于无穷"
    z = z0 * (1+at_input) / (1-at_input)
    return dict(real_ohms=number(z.real), imaginary_ohms=number(z.imag))


def plot(text, payload):
    if (payload.get("line_state") or payload.get("practice") or payload.get("study_skill")
            or payload.get("method") not in (None, "visual") or payload.get("exam_dialogue")
            or re.search(r"不要.{0,6}图|不画|纯文字|只要文字|有耗线|有损线", text)):
        return None
    compact = re.sub(r"\s+", "", text).lower()
    about_length = re.search(r"线长|传输线的?长度|改变长度|距负载|电长度|无损线|线段长度", compact)
    if not ((about_length and re.search(r"阻抗|驻波|反射系数|z_?in", compact))
            or (re.search(r"史密斯|smith", compact) and re.search(r"阻抗|负载|交互|画|拖动|演示|线长", compact))):
        return None
    def param(pattern, default):
        found = re.search(pattern + r"(?:阻抗)?(?:是|为|取|=|＝|设为|固定为)?(\d+(?:\.\d+)?)", compact)
        return float(found[1]) if found else default
    z0 = param(r"(?:特性阻抗|特征阻抗|z_?0)", 50)
    r = param(r"(?:负载|z_?l)", 100)
    x = re.search(r"(?:负载|z_?l)[^，。；,]{0,18}?([+-])j(\d+(?:\.\d+)?)", compact)
    length = re.search(r"(\d+(?:\.\d+)?)λ", compact)
    frac = re.search(r"λ/([1-9]\d*)", compact)
    try:
        return Parameters(z0=z0, r=r, x=float(x[1]+x[2]) if x else 0,
                          length=1/int(frac[1]) if frac else (float(length[1]) if length else .25)).model_dump()
    except (ValueError, OverflowError):
        return None


def instructions(payload):
    trial = payload.get("line_state") or payload.get("line_plot")
    if not trial:
        return ""
    return ("学生按发送时的圆图快照追问，‘现在’‘这里’指这组参数，不要引用旧参数。" if payload.get("line_state")
            else "本次回复下方会直接嵌入史密斯圆图，可拖动线长、调整负载、切换网格。结合起始示例说明原因。"
                 "没有明说的数值只作示例。不要另给文件、代码、链接或声称用户需要下载。") + (
        f"无损线，特性阻抗 {trial['z0']} Ω，负载 {trial['r']}{trial['x']:+g}j Ω，"
        f"沿线从负载向信号源 {trial['length']} λ，当前输入阻抗 {reading(trial)}。"
        "用 Γin=ΓL·exp(−j4πℓ/λ) 核对。不要假设学生已经理解。")
