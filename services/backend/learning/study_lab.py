"""Read an explicitly supplied CSV as measurements. Never fill gaps or sort rows."""
import csv
import codecs
import os
from pathlib import Path

from fastapi import HTTPException
from decimal import Decimal, localcontext
from io import StringIO
import re

_NUMBER = re.compile(r"[+-]?(?:\d{1,18}(?:\.\d{0,18})?|\.\d{1,18})(?:[Ee][+-]?\d{1,2})?")
_GAPS = {"", "-", "—", "--", "/", "缺失", "缺测", "null", "nan", "n/a", "na"}
_TIME = re.compile(r"^(?:时间|时刻|time|t)(?:$|[_/（(\[ \-]|ms|us|s|秒|分钟)", re.I)


def number(value):
    return Decimal(value) if _NUMBER.fullmatch(value) else None


def intervals(rows, index, label):
    """Describe actual contiguous differences, without assuming a sampling plan."""
    groups, non_increasing, previous = [], [], None
    with localcontext() as context:
        context.prec = 280
        for line, values in rows:
            current = number(values[index]) if index < len(values) else None
            if previous and current is not None:
                delta = current - previous[1]
                if delta <= 0:
                    non_increasing.append(line)
                if groups and groups[-1][1] == previous[0] and delta == groups[-1][2]:
                    groups[-1][1] = line
                else:
                    groups.append([previous[0], line, delta])
            previous = (line, current) if current is not None else None
    if not groups:
        return "", ""
    summary = "，".join(f"第 {a} 至 {b} 行相邻差为 {v}" for a, b, v in groups[:5])
    if len(groups) > 5:
        summary += "（仅列前 5 段）"
    check = ""
    if non_increasing:
        check = f"第 {non_increasing[0]} 行的时间没有递增。请核对是否重新开始了采样。"
    elif len({v for _, _, v in groups}) > 1:
        check = "时间间隔有变化。若实验要求等间隔采样，请对照采集设置和原始记录。"
    return f"按 {label} 的原始顺序，{summary}。", check


MAX_BYTES = 2 * 1024 * 1024
MAX_RECORDS = 20_000


def audit_file(asset):
    """All entry points read the authorized file, never a model's preview."""
    if asset.internal_snapshot or Path(asset.name).suffix.lower() != ".csv":
        raise HTTPException(404, "找不到这份实验数据")
    try:
        with (Path(os.environ["FILE_ROOT"]) / asset.id).open("rb") as fp:
            raw = fp.read(MAX_BYTES + 1)
    except OSError as exc:
        raise HTTPException(404, "实验原件暂时无法读取") from exc
    limited = len(raw) > MAX_BYTES
    encodings = ("utf-16",) if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)) else ("utf-8-sig", "gb18030")
    for encoding in encodings:
        try:
            text = codecs.getincrementaldecoder(encoding)().decode(raw[:MAX_BYTES], final=not limited)
        except UnicodeError:
            continue
        if result := audit_csv({"text": text, "truncated": limited, "name": asset.name}):
            return result
        break
    raise HTTPException(422, "没有读到可核对的数值列。请保留表头和单位，用逗号或制表符分列，再发一次 CSV。")


def audit_csv(item):
    text = item.get("text", "").lstrip("\ufeff")
    if not text or not item.get("name", "").lower().endswith(".csv"):
        return None
    if item.get("truncated"):
        text = text.rpartition("\n")[0]
    head = text.partition("\n")[0]
    delimiter = max([",", "\t", ";", "，"], key=head.count)
    if delimiter not in head:
        return None
    reader = csv.reader(StringIO(text), delimiter=delimiter, strict=True)
    try:
        rows = []
        for row in reader:
            if len(row) > 64 or any(len(v) > 256 for v in row):
                return None
            if any(v.strip() for v in row):
                rows.append((reader.line_num, [v.strip() for v in row]))
            if len(rows) > MAX_RECORDS + 1:
                break
    except csv.Error:
        return None
    if len(rows) < 2 or not 2 <= len(rows[0][1]) <= 32:
        return None
    has_title = all(number(v) is None for v in rows[0][1]) and any(rows[0][1])
    if has_title:
        _, labels = rows.pop(0)
    else:
        labels = [f"第 {n+1} 列" for n in range(len(rows[0][1]))]
    if any(len(v) > 64 for v in labels):
        return None
    labels = [v or f"第 {n+1} 列" for n, v in enumerate(labels)]
    limited = bool(item.get("truncated") or len(rows) > MAX_RECORDS)
    rows = rows[:MAX_RECORDS]
    prefix = "文件较长，仅核对开头的完整记录。" if limited else ""
    flagged = set()
    observed = [f"{prefix}已读取 {len(rows)} 行数据和 {len(labels)} 列，原文件第 {rows[0][0]} 至 {rows[-1][0]} 行。"]
    checks, sparse, unlabelled = [], [], []
    for n, label in enumerate(labels):
        col = [(line, row[n] if n < len(row) else "") for line, row in rows]
        gaps = [line for line, v in col if v.lower() in _GAPS]
        if gaps:
            flagged.update(gaps[:5])
            at = "、".join(map(str, gaps[:5])) + (" 等" if len(gaps) > 5 else "")
            sparse.append(f"{label} 第 {at} 行")
        numeric = [(v, line, raw) for line, raw in col if (v := number(raw)) is not None]
        if not numeric:
            continue
        if len(numeric) + len(gaps) < len(rows):
            line = next(i for i, v in col if v.lower() not in _GAPS and number(v) is None)
            flagged.add(line)
            unlabelled.append(f"{label} 第 {line} 行")
        if len(observed) < 5:
            lo, hi = min(numeric), max(numeric)
            values = f"均为 {lo[2]}" if lo[0] == hi[0] else (
                f"最小值 {lo[2]}（第 {lo[1]} 行），最大值 {hi[2]}（第 {hi[1]} 行）")
            observed.append(f"{label} 的 {len(numeric)} 个数值{values}。")
    if len(observed) == 1:
        return None
    if sparse:
        checks.append("有空白或缺测标记，保留原样。请核对" + "、".join(sparse[:5]) + "。")
    if unlabelled:
        checks.append("数值列中出现其他文本，请核对" + "、".join(unlabelled[:5]) + "。")
    mismatch = next((line for line, row in rows if len(row) != len(labels)), None)
    if mismatch:
        flagged.add(mismatch)
        checks.append(f"第 {mismatch} 行列数与首行不同，请检查分隔符。")
    if not has_title:
        checks.append("未识别到列名，请确认各列含义与单位。")
    for n, label in enumerate(labels):
        if _TIME.search(label):
            summary, check = intervals(rows, n, label)
            if summary:
                observed.append(summary)
            if check:
                checks.append(check)
            break
    next_step = "先核对标出的原行，保留原始值再作更正。" if sparse or mismatch or unlabelled else (
        "请确认列名中的单位和采样要求。仅凭这些数值无法判断仪器误差。")
    # Keep distant gaps visible in the in-chat sample, with their original
    # line numbers. Never write placeholders into the student's measurements.
    sample = set(sorted(flagged)[:12]) | {rows[0][0], rows[-1][0]}
    around = set()
    for i, (line, _) in enumerate(rows):
        if line in flagged and line in sample:
            around.update(n for n, _ in rows[max(i - 2, 0):i + 3])
            if len(around) >= 18:
                break
    sample.update(sorted(around - sample)[:20 - len(sample)])
    for line, _ in rows:
        if len(sample) >= 20:
            break
        sample.add(line)
    return {"observed": observed, "check": checks, "next_step": next_step,
            "table": {"labels": labels, "truncated": limited or len(rows) > len(sample),
                      "focus": sorted(sample & (around | flagged)) if len(sample) > 7 else [],
                      "rows": [{"line": n, "values": values, **({"check": True} if n in flagged else {})}
                               for n, values in rows if n in sample]}}
