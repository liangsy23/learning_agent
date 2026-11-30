import csv
import io
from datetime import datetime
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException, Request
from pydantic import AwareDatetime, BaseModel, Field, ValidationError, field_validator


class Slot(BaseModel):
    starts: AwareDatetime
    ends: AwareDatetime
    material_id: UUID | None = None
    chapter: str = Field(default="", max_length=240)
    teacher: str = Field(default="", max_length=120)
    location: str = Field(default="", max_length=120)

    @field_validator("teacher", "location", "chapter")
    @classmethod
    def safe_text(cls, value):
        if "\x00" in value:
            raise ValueError("文本含无效字符")
        return value.strip()


class Schedule(Slot):
    term: str = Field(min_length=1, max_length=120)
    course: str = Field(min_length=1, max_length=120)
    weeks: int = Field(default=1, ge=1, le=52)
    first_week: int = Field(default=1, ge=1, le=52)
    week_pattern: Literal["all", "odd", "even"] = "all"
    timezone: str = "Asia/Shanghai"

    @field_validator("term", "course")
    @classmethod
    def nonempty_name(cls, value):
        if not value.strip() or "\x00" in value:
            raise ValueError("名称为空或含无效字符")
        return value.strip()


CSV_COLUMNS = {
    "学期": "term",
    "课程": "course",
    "上课时间": "starts",
    "下课时间": "ends",
    "起始教学周": "first_week",
    "覆盖周数": "weeks",
    "周次规则": "week_pattern",
    "教师": "teacher",
    "地点": "location",
}
PATTERNS = {"每周": "all", "单周": "odd", "双周": "even"}


async def csv_schedules(request: Request) -> list[tuple[int, Schedule]]:
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 128 * 1024:
            raise HTTPException(413, "课表文件上限为 128 KiB")
        raw.extend(chunk)
    try:
        source = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(422, "请使用 UTF-8 编码的 CSV 文件")
    reader = csv.reader(io.StringIO(source, newline=""), strict=True)
    entries = []
    zone = ZoneInfo("Asia/Shanghai")
    try:
        columns = [c.strip() for c in next(reader, [])]
        required = {"学期", "课程", "上课时间", "下课时间"}
        if (
            not required.issubset(columns)
            or len(set(columns)) != len(columns)
            or set(columns) - CSV_COLUMNS.keys()
        ):
            raise HTTPException(422, "CSV 表头不匹配，请使用课表模板")
        for row in reader:
            if not row or (len(row) == 1 and not row[0].strip()):
                continue
            line = reader.line_num
            if len(entries) >= 100:
                raise HTTPException(422, "每次最多导入 100 行排课")
            if len(row) != len(columns):
                raise HTTPException(422, f"第 {line} 行列数与表头不一致")
            data = {
                CSV_COLUMNS[c]: v.strip() for c, v in zip(columns, row) if v.strip()
            }
            for key in ("starts", "ends"):
                try:
                    data[key] = datetime.strptime(
                        data.get(key, ""), "%Y-%m-%d %H:%M"
                    ).replace(tzinfo=zone)
                except ValueError:
                    raise HTTPException(
                        422, f"第 {line} 行时间须为 YYYY-MM-DD HH:MM（北京时间）"
                    )
            if "week_pattern" in data:
                if data["week_pattern"] not in PATTERNS:
                    raise HTTPException(
                        422, f"第 {line} 行周次规则须填每周、单周或双周"
                    )
                data["week_pattern"] = PATTERNS[data["week_pattern"]]
            try:
                entries.append((line, Schedule.model_validate(data)))
            except ValidationError as exc:
                invalid = {err["loc"][0] for err in exc.errors()}
                labels = "、".join(c for c in columns if CSV_COLUMNS[c] in invalid)
                raise HTTPException(422, f"第 {line} 行请检查{labels}") from exc
    except csv.Error:
        raise HTTPException(422, f"第 {reader.line_num} 行 CSV 格式无效")
    if not entries:
        raise HTTPException(422, "课表文件没有排课数据")
    return entries
