"""Course names as students write them. A short name must resolve uniquely."""
import re
import unicodedata

# Restrict abbreviations to plausible full names, never a global replacement
# inside a student's question. The catalog remains the authority.
SPOKEN = {
    "数电": r"数字(?:电子|电路|逻辑)",
    "模电": r"模拟(?:电子|电路)",
    "高数": r"高等数学",
    "大物": r"大学物理",
    "线代": r"线性代数",
    "计网": r"计算机网络",
    "计组": r"计算机组成",
    "马原": r"马克思主义基本原理",
    "毛概": r"毛泽东思想",
    "近代史纲要": r"中国近现代史纲要",
    "概率论": r"概率论",
    "随机信号": r"随机信号",
}


def key(text):
    return re.sub(r"[^a-z0-9\u3400-\u9fff]", "", unicodedata.normalize("NFKC", text).casefold())


def names_for(course):
    name = key(course)
    if len(name) < 2:
        return []
    names = {name}
    prefix = re.split(r"与|及其|和|基础|原理|导论|概论|教程", name)[0]
    if len(prefix) >= 3:
        names.add(prefix)
    names.update(word for word, pattern in SPOKEN.items() if re.match(pattern, name))
    return sorted(names, key=lambda word: (-len(word), word))


def matches(catalog, text):
    """Keep separate mentions. Ignore a suffix wholly inside a longer name."""
    line = key(text)
    spans = []
    for cid, row in catalog.items():
        full = key(row["course"])
        for word in names_for(row["course"]):
            for match in re.finditer(re.escape(word), line):
                start, end = match.span()
                # 提高数学成绩 and so on are not course mentions.
                if word == "高数" and line[max(0, start-1):end+1] == "提高数学":
                    continue
                if word.isascii() and ((start and line[start-1].isascii()) or
                                       (end < len(line) and line[end].isascii())):
                    continue
                spans.append((start, end, word == full, cid))
    # Larger mentions precede their contained aliases. Equal mentions of
    # different courses must survive for term disambiguation. Avoid a quadratic
    # scan for the same course name repeated throughout pasted study material.
    chosen = set()
    left = right = -1
    full = False
    for start, end, exact, cid in sorted(spans, key=lambda x: (x[0], -x[1], not x[2])):
        if end > right:
            left, right, full = start, end, exact
        if start == left and end == right and (exact or not full):
            chosen.add(cid)
    return chosen


def infer_course(catalog, text):
    ids = matches(catalog, text)
    if len(ids) == 1:
        return next(iter(ids))
    # A current term can disambiguate multiple offerings of the same subject.
    # Never use it to silently drop an explicitly mentioned second subject.
    if len({key(catalog[i]["course"]) for i in ids}) == 1:
        active = [cid for cid in ids if catalog[cid].get("current")]
        return active[0] if len(active) == 1 else None
    return None
