"""Conservative, auditable classroom requirements, independent of model batches.

The model can locate a candidate. Only a source clause can supply the action,
polarity and scope. No speaker label is inferred from a diarization number.
"""
import re


ACTIONS = {
    "derive": r"推导|推演|推公式",
    "prove": r"证明|论证",
    "read": r"读(?:出|图|数|取|表|谱)|看懂|识图|判读",
    "calculate": r"计算|算出|求解|换算",
    "draw": r"画出|绘[制图]|作图",
    "design": r"设计|搭建",
    "explain": r"说明|解释|阐述|简述",
    "define": r"定义|概念|背诵",
    "distinguish": r"判断|区分|辨别",
    "measure": r"测量|测定",
}
LABELS = dict(derive="推导", prove="证明", read="读图或读取", calculate="计算", draw="作图",
              design="设计", explain="解释", define="定义", distinguish="判断", measure="测量",
              apply="后续应用")
OLD = re.compile(r"去年|往年|上学期|上次|历年|以前|上届|上一个学期")
NOW = re.compile(r"今年|这次|本次|这学期|本学期|本届|本学年|此次|这回")
SESSION = re.compile(r"期中|期末|补考|随堂测验|月考|小测|实验考核|闭卷|开卷")
REVISE = re.compile(r"更正|修正|纠正|说错|改[口成为]|以这(?:个|次)为准|收回[刚前]")
NEGATIVE = re.compile(r"不再(?:要求|考)|不(?:作要求|要求|用|需要|必|考|需|会考|纳入|涉及|在.{0,6}范围)|无需|免考|不做要求|跳过|不作为考点")
POSITIVE = re.compile(r"要会|必须|要求|需要|掌握|必会|要能|会考|只考|也考|(?<![思参备报赶高入监联重补模])考(?:查|察|核|试)?(?!虑)|列入|重点|得会|要[求算读推证]")
CONDITION = re.compile(r"如果|假如|可能|视情况|待定|若|除非|才(?:会|考|要求)|不一定|未必|不确定|不是不|并非不")
QUESTION = re.compile(r"[?？]|(?:吗|么|呢)\s*$|是否|要不要|会不会|请问|老师[，,]")
USE = re.compile(r"以后|今后|将来|工程上|实际应用|后面.{0,15}用|用于|用到|派上用场")
SENTENCE = re.compile(r"[^。；;！？!?\n]+[。；;！？!?\n]?")
CLAUSE = re.compile(r"[^，,。；;！？!?\n]+[？?]?")
TRUSTED = {"teacher", "instructor", "教师", "老师", "notice", "syllabus"}


def actions(clause):
    matches = sorted((m.start(), m.end(), key) for key, pattern in ACTIONS.items()
                     for m in re.finditer(pattern, clause))
    seen = set()
    previous = None
    for i, (start, end, key) in enumerate(matches):
        if key in seen:
            continue
        seen.add(key)
        # “只考读图而不考推导” has two independent predicates.
        left = matches[i - 1][1] if i else 0
        right = matches[i + 1][0] if i + 1 < len(matches) else len(clause)
        head = clause[left:start]
        tail = clause[end:right]
        if i + 1 < len(matches) and re.search(r"但|而|且|只|也|不考", tail):
            tail = re.split(r"但|而|且|只|也|不考", tail)[0]
        scope = head + clause[start:end] + tail
        if NEGATIVE.search(scope):
            previous = False
        elif POSITIVE.search(scope):
            previous = True
        elif previous is not None and re.search(r"和|并|以及|及|或|、|与", head):
            pass  # The previous predicate also governs this coordinated action.
        elif not NEGATIVE.search(clause) and POSITIVE.search(clause):
            previous = True
        else:
            previous = None
        if previous is not None:
            yield key, previous


def settle(items):
    """Preserve both sides unless an explicit later correction names this exact action."""
    groups = {}
    for item in items:
        if item["status"] not in ("active", "conflict"):
            continue
        key = item["topic"], item["action"], item["session"]
        group = groups.setdefault(key, [])
        if item["correction"]:
            for previous in group:
                previous["status"] = "superseded"
            group.clear()
        group.append(item)
        if len({r["required"] for r in group}) > 1:
            for r in group:
                r["status"] = "conflict"
    return items


def trusted_speaker(row):
    confidence = row.get("speaker_confidence", 1)
    return (str(row.get("speaker") or "").lower() in TRUSTED and type(confidence) in (float, int)
            and .75 <= confidence <= 1)


def clauses(segments):
    """Keep conditionals until a sentence boundary, including ASR splits."""
    pending = None
    for i, row in enumerate(segments):
        speaker = str(row.get("speaker") or "unknown").lower()
        conditional, pending = pending == speaker, None
        if speaker in {"student", "学生", "learner"}:
            continue
        for match in SENTENCE.finditer(row["text"]):
            line = match.group()
            if QUESTION.search(line.rstrip("。；;！!\n")):
                conditional = False
                continue
            for clause in CLAUSE.finditer(line):
                text = clause.group().strip()
                if not text:
                    continue
                conditional = conditional or bool(CONDITION.search(text))
                yield i, row, speaker, text, conditional
            if line.endswith(("。", "；", ";", "！", "!", "\n")):
                conditional = False
        if conditional:
            pending = speaker


def extract_requirements(segments, chapter=""):
    topic = chapter.strip() or "本课"
    session = "本课"
    historic = False
    last_scope = -10
    result = []
    correction = False
    for i, row, speaker, original, conditional in clauses(segments):
        if i - last_scope > 3:
            session, historic = "本课", False
        if i - last_scope > 1:
            correction = False
        # Keep quote offsets exact, including cases with no punctuation
        # between a historic statement and the current exam.
        old, now = OLD.search(original), NOW.search(original)
        parts = [original]
        if old and now:
            split = max(old.start(), now.start())
            parts = [original[:split], original[split:]]
        for quote in parts:
            title = re.match(r"([^：:]{2,36})[：:]", quote)
            if title and not (NOW.search(title[1]) or OLD.search(title[1]) or SESSION.search(title[1])
                              or REVISE.search(title[1]) or title[1] in TRUSTED):
                topic = title[1].strip()
            if OLD.search(quote):
                historic = True
                last_scope = i
            if NOW.search(quote):
                historic = False
                last_scope = i
            if exam := SESSION.search(quote):
                session, last_scope = exam[0], i
            if REVISE.search(quote):
                correction, last_scope = True, i
            application = USE.search(quote) and not (POSITIVE.search(quote) or NEGATIVE.search(quote))
            trusted = trusted_speaker(row)
            claims = [("apply", None)] if application else list(actions(quote))
            for action, required in claims:
                if historic:
                    status = "historic"
                elif conditional:
                    status = "conditional"
                elif not trusted:
                    status = "unconfirmed"
                elif application:
                    status = "application"
                else:
                    status = "active"
                result.append(dict(
                    topic=topic, action=action, label=LABELS[action], required=required,
                    session=session if not application else "应用", status=status,
                    speaker=speaker, quote=quote, segment=i, start_ms=row.get("start_ms"),
                    end_ms=row.get("end_ms"), page=row.get("page"), correction=correction,
                ))
            if claims:
                correction = False
    return settle(result)


def supports_claim(segments, claim, chapter=""):
    """Fail closed for a true substring with a reversed or invented conclusion."""
    i = claim.get("segment")
    if type(i) is not int or not 0 <= i < len(segments) or type(claim.get("required")) is not bool:
        return False
    return any(item["status"] == "active" and
               all(item[k] == claim.get(k) for k in ("segment", "action", "quote", "required")) and
               all(k not in claim or claim[k] == item[k] for k in ("session", "start_ms", "end_ms"))
               for item in extract_requirements(segments, chapter or claim.get("topic", "")))
