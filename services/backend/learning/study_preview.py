"""Small, verbatim, reversible reading prompts from the visible page.

The library stores flattened text. A slide title, bullets, a missing equation
and the next line of prose may all be adjacent. No bare copula is a definition.
"""
import re

# Only split on real sentence/list boundaries. Private-use glyphs from common
# PowerPoint bullets are separators. Other undecodable symbols poison a quote.
BREAK = re.compile(r"[\r\n；;。！？•●◼▪◆▶◎■◉★\uf06c\uf06e\uf0d8\uf0fc\uf075]+|(?<=[a-z])\.(?=\s+[A-Z]|\s*$)")
LAYOUT = re.compile(r"版权|目录|[上下]一?页|课后作业|习题|下图|由图|图中|图[A-Z0-9]|\s[/|]\s|"
                    r"(?:^|\s)(?:\d{1,3}(?:\.\d+){1,4}|\d{2,3})\s|^第.{1,3}[讲章节]|"
                    r"^(?:例|表|图)\s*\d|(?:[a-zA-Z]\s*)?第\d+页|^\s*n[\u3400-\u9fff]|"
                    r"^(?:于是|所以|分别求|求证|再代入|请将)|(?:在|为|的)\s+的|"
                    r"^(?:[一二三四五六七八九十\d]+[、.]|\([ivx]+\))|(?:那么|则|令|设)\s+(?:为|是|等于)")
BROKEN = re.compile(r"[\u0000-\u0008\u000b-\u001f\ufffd\u25a1\u3038-\u303a\ue000-\uf8ff]|"
                    r"\(cid:\d+\)|_{2,}|…{2}|(?i:https?://|www\.)|\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2}")
CJK = re.compile(r"[\u3400-\u9fff]")
WORD = re.compile(r"[A-Za-z]{2,}")
INLINE_VALUE = re.compile(r"(?<=[\u3400-\u9fff])\s([a-zA-Z0-9])\s(?=[\u3400-\u9fff])")
TERM = r"[\u3400-\u9fffA-Za-z][\u3400-\u9fffA-Za-z0-9·]{1,14}"
DEFINE = re.compile(rf"(?:所谓)?(?P<term>{TERM})(?:，|,)?\s*"
                    r"(?:是指(?!数|针|令|标|南)|指的是|定义为|是一种|是一类)\s*(?P<meaning>.{8,110})")
NAME = re.compile(rf"(?P<meaning>.{{8,105}}?)(?:称为|叫做|称作)\s*(?P<term>{TERM})")
NOT_TERM = re.compile(r"^(?:我|你|他|它|这|那|若|当|设|假如|假设|如果|如图|根据|对于|由于|"
                      r"因为|因此|所以|这里|其中|例如|例题|注意|以下|上述|是否|一般|所谓|则|把|将)"
                      r"|(?:但|和|不|就|并|可|的|还|只|个|才|总|又|都|也|则|分别|通常|可以|仍然|"
                      r"应该|需要|称|能|全|里面|始终)$")
MISSING = re.compile(r"^(?:[,，。；：:、=)]|下图|如下|上式|下式|其[中为])|"
                     r"(?:如下|如图|见图|下式|可得|得到|即|分别为|其中|[，,：:=+\-*/、(（])$|"
                     r"\(\s*\)|（\s*）|[，,]\s*[,，。；：:、]|[=≜∑∫√]|[（(]\s*\d+\s*[）)]\s*$")


def readable(sentence):
    """Fail closed on glyph runs, dates, equations, title walls and short labels."""
    if (not 10 <= len(sentence) <= 150 or BROKEN.search(sentence) or MISSING.search(sentence)
            or LAYOUT.search(sentence) or sentence.count("：") > 1):
        return False
    if any(sentence.count(start) != sentence.count(end) for start, end in ("()", "（）", "[]", "【】")):
        return False
    if re.search(r"(?:\b[A-Za-z0-9]\s+){3,}|\d{4,}|^\d+\s*[/\-]\s*\d+", sentence):
        return False
    n = len(CJK.findall(sentence))
    if n >= 8 and n >= .55 * len(sentence):
        # A single variable or digit in Chinese prose often has padding on
        # both sides. Ignore it for scoring only. The quote stays verbatim.
        spaces = INLINE_VALUE.sub(r"\1", sentence).count(" ")
        return (not re.search(r"\s\d{1,3}$|^\d{1,3}\s|\d{1,3}\s*(章|节)\s", sentence)
                and spaces <= max(2, len(sentence) // 12))
    return (n == 0 and len(WORD.findall(sentence)) >= 7 and
            re.search(r"\b(?:is|are|can|has|have|will|means|describes|represents)\b", sentence, re.I)
            and sum(c.isalpha() for c in sentence) >= .71 * len(sentence))


def recall(sentence):
    if re.search(r"[?？:：]|什么|怎么|是否|为什么|哪[个一种些]|下列|如图|反之，\s*称为", sentence):
        return None
    for form in (DEFINE, NAME):
        m = form.fullmatch(sentence)
        if not m:
            continue
        term, meaning = m["term"], m["meaning"]
        if (NOT_TERM.search(term) or len(CJK.findall(meaning)) < 7
                or term.casefold() in meaning.replace(" ", "").casefold() or MISSING.search(meaning)):
            continue
        # Preserve every character except the hidden term, including spaces.
        i, j = m.span("term")
        return {"quote": sentence, "prompt": sentence[:i] + "____" + sentence[j:], "answer": term}


def preview_pack(text):
    """Prefer a checkable term. Otherwise give a complete, readable excerpt or just a link."""
    if not text:
        return None
    source = text[:1500]
    best = None
    start = 0
    for stop in [*BREAK.finditer(source), None]:
        end = stop.start() if stop else len(source)
        sentence = source[start:end].strip()
        start = stop.end() if stop else end
        if not sentence or (not stop and len(source) == 1500):
            continue
        if (stop and "？" in stop[0]) or not readable(sentence):
            continue
        if pack := recall(sentence):
            return pack
        complete = stop and stop[0][0] in "。；."
        if not complete and not re.search(r"是|为|表示|可以|能够|称作|取决于|随着|具有|等于|需要", sentence):
            continue
        value = (3 if complete else 0) + (2 if 18 <= len(sentence) <= 85 else 0)
        if value == 0 or (best and value <= best[0]):
            continue
        best = value, sentence
    return {"quote": best[1]} if best else None
