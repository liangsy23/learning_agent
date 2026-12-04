"""BUPT teaching portal adapter. Parse timetable HTML only; never request school passwords."""
import re
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from pydantic import BaseModel, Field

from .timetable import Schedule


class Node:
    def __init__(self, tag="", attrs=()):
        self.tag, self.attrs, self.children = tag, dict(attrs), []

    def text(self):
        return " ".join(c.text() if isinstance(c, Node) else c for c in self.children)

    def find(self, tag=None, cls=None):
        for child in self.children:
            if isinstance(child, Node):
                if (tag is None or child.tag == tag) and (cls is None or cls in child.attrs.get("class", "").split()):
                    yield child
                yield from child.find(tag, cls)


class Tree(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.root = Node()
        self.stack = [self.root]
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        n = Node(tag, attrs)
        self.stack[-1].children.append(n)
        if tag not in {"input", "br", "img", "meta", "link", "hr", "source", "wbr"}:
            self.stack.append(n)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        self.stack[-1].children.append(data)


class SchoolPage(BaseModel):
    html: str = Field(max_length=350_000)


class SchoolSnapshot(BaseModel):
    school: str = "bupt"
    term: str = Field(min_length=1, max_length=120)
    anchor_date: date
    anchor_week: int = Field(ge=1, le=52)
    pages: list[SchoolPage] = Field(min_length=1, max_length=24)
    complete: bool = False


def parse_snapshot(body: SchoolSnapshot):
    if body.school != "bupt":
        raise HTTPException(422, "目前支持北京邮电大学教务系统")
    monday = body.anchor_date - timedelta(days=body.anchor_date.weekday(), weeks=body.anchor_week - 1)
    zone = ZoneInfo("Asia/Shanghai")
    result, seen, times = [], set(), {}
    trees = [Tree(p.html).root for p in body.pages]
    for tree in trees:
        for cell in tree.find("th"):
            text = cell.text().strip()
            match = re.match(r"^(\d{1,2})\s+.*?(\d{1,2}:\d{2})\s*[-~～]\s*(\d{1,2}:\d{2})", text)
            if match:
                times[int(match[1])] = [match[2], match[3]]
        for row in tree.find(cls="row-one"):
            label = next(row.find("h5"), None)
            clocks = re.findall(r"\b\d{1,2}:\d{2}\b", row.text())
            if label and label.text().strip().isdigit() and len(clocks) == 2:
                times[int(label.text().strip())] = clocks
    # Convert the semester grid into the same explicit schedule representation.
    # A cell may contain several teachers/week ranges separated by dashed lines.
    for tree in trees:
        for cell in list(tree.find(cls="kbcontent")):
            weekday = re.search(r"-([1-7])-2$", cell.attrs.get("id", ""))
            if not weekday:
                continue
            groups, group = [], []
            for child in cell.children:
                if isinstance(child, str) and re.fullmatch(r"\s*-{3,}\s*", child):
                    groups.append(group); group = []
                else:
                    group.append(child)
            groups.append(group)
            for group in groups:
                names = [x.strip() for x in group if isinstance(x, str) and x.strip()]
                fields = {x.attrs.get("title"): x.text().strip() for x in group if isinstance(x, Node) and x.tag == "font"}
                if not names or not fields.get("周次(节次)"):
                    continue
                match = re.fullmatch(r"([\d,，、\-\s]+)\(周\)([单双])?\[([\d\-、,]+)节\]", fields["周次(节次)"])
                if not match:
                    raise HTTPException(422, f"暂不能识别《{names[0]}》的学期排课规则")
                card = Node("div", [("class", "table-class")])
                heading = Node("h4"); heading.children = [names[0]]; card.children.append(heading)
                values = {"上课时间": f"第{match[1]}周{match[2] or ''} {weekday[1]}[{match[3]}]节",
                          "上课地点": fields.get("教室", ""), "教师": fields.get("老师", "")}
                for key, value in values.items():
                    line = Node("li"); line.children = [key + ":" + value]; card.children.append(line)
                tree.children.append(card)
    for tree in trees:
        for card in tree.find(cls="table-class"):
            heading = next(card.find("h4"), None)
            if heading is None:
                continue
            course = heading.text().strip()
            fields = {}
            for line in card.find("li"):
                key, sep, value = re.sub(r"\s+", " ", line.text()).strip().replace("：", ":").partition(":")
                if sep:
                    fields[key] = value.strip()
            schedule = fields.get("上课时间", "")
            if not schedule:
                continue
            match = re.fullmatch(r"第([\d,，、\-\s]+)周\s*(?:([单双])周?)?\s*([1-7])\s*\[([\d\-、,]+)\]节", schedule)
            if not match:
                raise HTTPException(422, f"暂不能识别《{course}》的排课规则：{schedule}，未导入任何课次")
            week_spec, parity, weekday, periods = match.groups()
            weeks = set()
            for part in re.split(r"[,，、]", week_spec):
                bounds = [int(x) for x in part.strip().split("-")]
                if not bounds or len(bounds) > 2 or not 1 <= min(bounds) <= max(bounds) <= 52:
                    raise HTTPException(422, "教学周范围无效")
                weeks.update(range(bounds[0], bounds[-1] + 1))
            slots = [int(x) for x in re.findall(r"\d+", periods)]
            first, last = min(slots), max(slots)
            if first not in times or last not in times:
                raise HTTPException(422, f"缺少第 {first}–{last} 节的真实作息时间，请重新读取完整课表页面")
            for week in sorted(weeks):
                if parity and week % 2 != (1 if parity == "单" else 0):
                    continue
                day = monday + timedelta(weeks=week - 1, days=int(weekday) - 1)
                start = datetime.combine(day, datetime.strptime(times[first][0], "%H:%M").time(), zone)
                end = datetime.combine(day, datetime.strptime(times[last][1], "%H:%M").time(), zone)
                key = (course, start.isoformat())
                item = Schedule(term=body.term, course=course, starts=start, ends=end, first_week=week,
                                location=fields.get("上课地点", ""), teacher=fields.get("任课教师", fields.get("教师", "")))
                if key not in seen:
                    seen.add(key)
                    result.append(item)
                elif any(r.course == course and r.starts == start and (r.ends != end or r.location != item.location) for r in result):
                    raise HTTPException(422, f"《{course}》同一时间有不同排课，请核对后再导入")
    if not result:
        raise HTTPException(422, "没有读到课表。请先登录北邮教务系统并打开个人中心的课表页")
    return sorted(result, key=lambda r: (r.starts, r.course))
