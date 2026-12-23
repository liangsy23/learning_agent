"""Assemble a short reading path from separately retrieved, ordered neighborhoods."""
import re
from uuid import NAMESPACE_URL, uuid5

from .lesson_requirements import ACTIONS, LABELS, NEGATIVE, OLD, QUESTION, trusted_speaker
from .study_retrieval import excerpt, topics

ROLES = dict(primary="主教材", slides="课堂讲义", supplement="补充教材",
             homework="作业", resume="回到主教材", notice="课程通知", syllabus="教学大纲")
PRINT = re.compile(r"^(?:印页|书页|页码)\s*[：:]?\s*(\d{1,5})\b")
ALIAS = re.compile(r"(?:又称|亦称|也叫|简称|英文为|别名|也称|即)\s*([a-zA-Z0-9\u3400-\u9fff -]{2,28})")
NUMBER = r"[〇零一二两三四五六七八九十百\d]{1,6}"
PROBLEM = re.compile(rf"(?:第\s*({NUMBER})\s*题|(?:习题|题号|作业题?)\s*(\d+(?:\.\d+)?))")
ASSIGNED = re.compile(rf"(?:作业|练习|对应题).{{0,6}}?第?\s*({NUMBER})\s*题")
DIGITS = "零一二三四五六七八九"
EXAMPLE = re.compile(r"例题[一二三四五六七八九十\d]*|例\s*[一二三四五六七八九十\d]+|算例|示例")
DERIVATION = re.compile(r"(?:推导|证明)(?:过程|部分|如下)?\s*[：:]|(?:下面|接下来)(?:推导|证明)")
CONTINUES = re.compile(r"见下页|接下页|未完|下页续|续例|续上页|接上页|续解")
STOP = re.compile(r"(?:例题|算例|示例)(?:结束|完毕)|解毕|至此得证|证毕")


def heading(text):
    text = PRINT.sub("", text.strip()).strip()
    first = re.split(r"[\n ，,。；;：:（(]", text, 1)[0]
    return re.sub(r"^(?:第.{1,5}[章讲节])|(?:小结|总结|复习|概述)$", "", first)[:36]


def terms_for(topic, source):
    terms = [topic.strip()] if topic.strip() else []
    if not terms:
        title = heading(source)
        terms = [title] if len(title) > 1 else topics(source)
    aliases = [m.strip() for m in ALIAS.findall(source)]
    return list(dict.fromkeys(t.casefold() for t in [*terms, *aliases] if len(t) >= 2))[:10]


def printed(doc, n, text):
    if match := PRINT.match(text.strip()):
        return int(match[1]) or None
    if doc.get("printed_offset") is not None and n - doc["printed_offset"] > 0:
        return n - doc["printed_offset"]
    return None


def link(doc, n, role, terms=(), *, body=None, start=0):
    raw = doc["pages"].get(n, "")
    text = raw if body is None else body
    anchor = next((w for w in terms if w in text.casefold()), "")
    span = excerpt(text, anchor, size=530)
    material = doc["material_id"]
    key = str(uuid5(NAMESPACE_URL, f"alan:read:{role}:{material}:{n}:{start}:{len(text)}"))
    return dict(link_id=key, material_id=material, file_revision=material, name=doc["name"],
                page=n, printed_page=printed(doc, n, raw), excerpt=span["excerpt"],
                start=span["start"] + start, ocr=n in doc.get("ocr", ()), scan=not raw.strip())


def neighbors(pages, n, pattern, limit=8):
    low = high = n
    while low > n - limit and low-1 in pages and pattern(pages[low-1]):
        low -= 1
    while high < n + limit and high+1 in pages and pattern(pages[high+1]):
        high += 1
    return list(range(low, high+1))


def contains(body, terms):
    return any(t in body.casefold() for t in terms)


def slide_range(doc, mark, topic):
    pages = doc["pages"]
    at = mark["page"] if doc["material_id"] == mark.get("material_id") else None
    if at is None:
        at = next((n for n, body in sorted(pages.items()) if topic and topic in body), None)
    if at is None or at not in pages:
        return [], terms_for(topic, "")
    names = terms_for(topic, pages[at])
    group = neighbors(pages, at, lambda body: contains(body, names)) if contains(pages[at], names) else [at]
    return group, terms_for(topic, "\n".join(pages[n][:600] for n in group))


def transitions(slides, group, mark):
    pages = slides["pages"] if slides else {}
    before = heading(pages.get(group[0]-1, "")) if group else ""
    after = heading(pages.get(group[-1]+1, "")) if group else ""
    context = (mark.get("audio") or {}).get("context", [])
    for s in context:
        if not before and (match := re.search(r"(?:先复习|讲完|刚讲过)([^，。！？ ]{2,24})", s["text"])):
            before = match[1]
        if not after and (match := re.search(r"(?:接着讲|回到|继续讲)([^，。！？ ]{2,24})", s["text"])):
            after = match[1]
    return before, after


def main_ranges(doc, before, after, terms, mark):
    pages = doc["pages"]
    following = [n for n, text in pages.items() if after and after in text]
    matches = [n for n, text in pages.items() if before and before in text]
    if matches and following:
        _, pivot, resume = min(((j-i, i, j) for i in matches for j in following if i < j),
                                      default=(0, max(matches), None))
    else:
        pivot, resume = max(matches, default=None), min(following, default=None)
    if pivot is None:
        if doc["material_id"] == mark.get("material_id"):
            pivot = mark["page"]
        else:
            pivot = next((i for i in sorted(pages) if contains(pages[i], terms)), None)
    group = [] if not pivot or pivot not in pages else neighbors(
        pages, pivot, lambda text: before in text if before else contains(text, terms))
    return [n for n in group if not resume or n < resume], resume


def find_example(doc, terms, needed, skip):
    """Rank complete examples first. Do not silently jump over a missing page."""
    pages, options = doc["pages"], []
    for n, text in sorted(pages.items()):
        if not contains(text, terms):
            continue
        if not EXAMPLE.search(text) and CONTINUES.search(text):
            continue
        parts = []
        incomplete = False
        for p in range(n, n+10):
            if p not in pages or not pages[p].strip():
                incomplete = True
                break
            block = pages[p]
            boundary = DERIVATION.search(block)
            if skip and boundary:
                block = block[:boundary.start()].rstrip()
            finish = STOP.search(block)
            if finish and not needed:
                block = block[:finish.end()]
            if block:
                parts.append((p, block))
            if skip and (boundary or finish):
                break
            if needed and re.search(r"推导结束|证明结束|证毕|推导完毕", block):
                break
            next_text = pages.get(p+1, "")
            if not (re.search(r"见下页|接下页|未完|下页续|[，,]$", block) or
                    CONTINUES.search(next_text[:64]) or (needed and DERIVATION.search(next_text[:48]))):
                break
        else:
            incomplete = True
        if not parts:
            continue
        combined = " ".join(body for _, body in parts)
        features = [bool(pattern.search(combined)) for pattern in (
            re.compile(r"条件|已知|假设|给定"), re.compile(r"见图|图示|图上|插图|如图"),
            re.compile(r"步骤|首先|第一步|先.+再"), EXAMPLE)]
        score = sum(features) + 2 * features[-1] + int(bool(STOP.search(combined)))
        score += 2 * int(needed and bool(DERIVATION.search(combined)))
        options.append(((not incomplete, score, -len(parts), -n), parts, incomplete))
    if not options:
        return None
    return max(options, key=lambda x: x[0])


def problem_labels(value):
    """Match the page's own label while querying both spoken and printed forms."""
    cleaned = value.replace("两", "二").replace("〇", "零")
    if len(cleaned) <= 6 and cleaned.isdecimal():
        n = int(cleaned)
    elif re.fullmatch(r"(?:[一二三四五六七八九]百零?)?[一二三四五六七八九]?十?[一二三四五六七八九]?", cleaned):
        hundreds, _, tail = cleaned.rpartition("百")
        tens, unit, ones = tail.removeprefix("零").partition("十")
        if not unit:
            ones, tens = tens, ""
        if len(ones) > 1:
            return {value}
        n = (100 * DIGITS.index(hundreds or "零") + 10 * DIGITS.index(tens or ("一" if unit else "零"))
             + DIGITS.index(ones or "零"))
    else:
        return {value}
    labels = {value, str(n)}
    if 0 < n < 1000:
        h, t, u = n//100, (n//10)%10, n%10
        text = DIGITS[h] + "百" if h else ""
        if t:
            text += ("" if not h and t == 1 else DIGITS[t]) + "十"
        elif h and u:
            text += "零"
        labels.add(text + (DIGITS[u] if u else ""))
    return labels


def assignment(slides, group, mark):
    context = (mark.get("audio") or {}).get("context", [])
    # Prefer the nearest explicit teacher assignment to a slide example.
    ordered = sorted(context, key=lambda s: abs(s["segment"] - mark["audio"]["segment"]))
    for s in ordered:
        if not trusted_speaker(s):
            continue
        for line in s["text"].split("。"):
            if ASSIGNED.search(line) and not any(p.search(line) for p in (OLD, QUESTION, NEGATIVE)):
                return line
    return " ".join(slides["pages"][n] for n in group) if group else ""


def question_terms(body):
    mention = ASSIGNED.search(body)
    if not mention:
        return []
    return [f"第{n}题" for n in sorted(problem_labels(mention[1]))]


def homework(doc, terms, body):
    mention = ASSIGNED.search(body)
    targets = problem_labels(mention[1]) if mention else set()
    options = []
    for n, text in sorted(doc["pages"].items()):
        questions = list(PROBLEM.finditer(text))
        for i, match in enumerate(questions):
            label = match[1] or match[2]
            end = questions[i+1].start() if i+1 < len(questions) else len(text)
            block = text[match.start():end].strip()
            if targets and targets.isdisjoint(problem_labels(label)):
                continue
            if contains(block, terms) or targets:
                options.append((int(contains(block, terms)), label, n, block, match.start()))
    return max(options, key=lambda x: x[0], default=None)


def plan_reading(topic, mark, docs, claims):
    steps, gaps, practice = [], [], []

    def step(role, links, why, stop):
        if links:
            steps.append(dict(role=role, label=ROLES[role], links=links, why=why, stop=stop))

    def first(role):
        return next((d for d in docs if d["role"] == role), None)

    slides = first("slides")
    group, terms = slide_range(slides, mark, topic) if slides else ([], terms_for(topic, ""))
    before, after = transitions(slides, group, mark)
    active = [r for r in claims if r["status"] in ("active", "confirmed")
              and (r["topic"] == topic or r["topic"].casefold() in terms)]
    if not active:
        gaps.append("尚无已核实的本次考核范围。可先按资料补读。")
    if any(r["status"] in ("unconfirmed", "conflict") for r in claims):
        gaps.append("部分要求待确认，暂不据此增加或删减练习。")
    required = list(dict.fromkeys(r["action"] for r in active if r["required"] is True))
    excluded = {r["action"] for r in active if r["required"] is False}
    needed = bool(set(required) & {"derive", "prove"})
    skip = not needed and bool(excluded & {"derive", "prove"})
    primary = first("primary")
    resume = None
    if primary:
        lead, resume = main_ranges(primary, before, after, terms, mark)
        step("primary", [link(primary, n, "primary", [before]) for n in lead],
             "接上插讲之前的内容。", "读到" + (before or "当前主题") + "结束。")
    if not steps:
        gaps.append("未找到主教材的对应前文。")
    if group:
        step("slides", [link(slides, n, "slides", terms) for n in group],
             "对照标记附近的讲义和课堂顺序。", "对照这一组页面，核对当时卡住的一步。")
    else:
        gaps.append("未找到相应的课堂讲义。")
    if not any(item["material_id"] == mark.get("material_id") and item["page"] == mark["page"]
               for s in steps for item in s["links"]):
        source = next((d for d in docs if d["material_id"] == mark.get("material_id")), None)
        if source:
            step("slides", [link(source, mark["page"], "marked", terms)], "保留你的原始位置。",
                 "这是手动标记，若翻错页可以校正。")
    candidates = []
    for doc in docs:
        if doc["role"] == "supplement":
            option = find_example(doc, terms, needed, skip)
            if option:
                candidates.append((*option, doc))
    if candidates:
        _, parts, incomplete, supplement = max(candidates, key=lambda item: item[0])
        if incomplete:
            gaps.append("补充教材例题不完整，请核对相邻原页或等待图文识别。")
        content = " ".join(s for _, s in parts)
        if not EXAMPLE.search(content):
            gaps.append("只找到相关段落，没有完整例题。")
        if needed and not re.search(r"推导|证明", content):
            gaps.append("本次需要推导或证明，但原文尚缺对应过程。")
        stop = ("读到例题结束，同页推导或证明先跳过。" if skip else
                "继续读到推导或证明结束。" if needed else "先读到例题结束，核对尚未确认的范围。")
        step("supplement", [link(supplement, n, "supplement", terms, body=block) for n, block in parts],
             "这份资料补足了当前主题的例题或解题步骤。", stop)
    else:
        gaps.append("补充教材没有找到可核对的相关内容。")
    context = assignment(slides, group, mark)
    work = first("homework")
    task = homework(work, terms, context) if work else None
    if task:
        _, number, n, block, start = task
        step("homework", [link(work, n, "homework", terms, body=block, start=start)],
             "按课堂指定题号或相同主题练习。", f"完成第{number}题，写下判断依据。")
    else:
        gaps.append("作业中没有找到可核验的题号。")
    if resume:
        step("resume", [link(primary, resume, "resume", [after])], "接回原教材顺序。", "从" + after + "继续。")
    else:
        gaps.append("主教材的返回位置待核对。")
    for action in required:
        if action not in ACTIONS:
            continue
        choices = [p for s in steps if s["role"] in ("supplement", "slides", "homework")
                   for p in s["links"] if re.search(ACTIONS[action], p["excerpt"])]
        if choices:
            source = next((c for c in choices if c.get("material_id") == (work or {}).get("material_id")), choices[0])
            practice.append(dict(action=action, label=LABELS[action], link_id=source["link_id"]))
        else:
            gaps.append("未找到可据以出题的" + LABELS[action] + "原文。")
    if any(p["scan"] for s in steps for p in s["links"]):
        gaps.append("扫描页暂时没有文字，可打开原图核对。")
    return dict(steps=steps, gaps=gaps, practice=practice)
