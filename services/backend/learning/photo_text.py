"""Extract legible words from a student's raster attachment for the reading tools."""
import csv
import io
import subprocess
from pathlib import Path

from fastapi import HTTPException

PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def photo_mime(path: Path) -> str | None:
    with path.open("rb") as photo:
        header = photo.read(12)
    if header.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return "image/webp"
    return None


def photo_text(path: Path) -> str:
    if not photo_mime(path):
        raise HTTPException(422, "这个文件无法作为照片打开")
    try:
        result = subprocess.run(["tesseract", str(path), "stdout", "-l", "chi_sim+eng", "--psm", "3", "tsv"],
                                capture_output=True, timeout=35, check=True)
    except FileNotFoundError as exc:
        raise HTTPException(503, "当前服务器尚未安装照片文字识别") from exc
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise HTTPException(422, "照片识别未完成，请裁出题目区域或补拍清晰照片") from exc
    rows = csv.DictReader(io.StringIO(result.stdout.decode("utf-8", "replace")), delimiter="\t", quoting=csv.QUOTE_NONE)
    lines = {}
    for row in rows:
        word = (row.get("text") or "").strip()
        if row.get("level") != "5" or not word:
            continue
        key = tuple(row.get(k) for k in ("page_num", "block_num", "par_num", "line_num"))
        confidence = float(row["conf"])
        lines.setdefault(key, []).append(word if confidence >= 60 else "〔字迹不清〕")
    return "\n".join(" ".join(words) for words in lines.values()) or "〔照片上没有辨认出可读文字〕"
