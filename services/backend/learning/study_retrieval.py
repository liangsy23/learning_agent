"""Find original spans in the current library, before any model round trip.

Use the same immutable page index as the reader. The database bounds the
shortlist across all visible files. Only small verbatim spans leave the worker.
"""
import hashlib
import re
import unicodedata

from sqlalchemy import case, func, or_, select

from .classroom_schema import courses
from .course_match import names_for
from .db import Asset
from .library_index import CJK_GAP, ready
from .library_schema import documents, pages

# Remove the framing, without requiring the topic to be in a course dictionary.
FRAME = re.compile(
    r"下(?:个)?(?:周|星期|礼拜)[一二三四五六日天]?|这(?:周|学期)|今天|明天|昨天|"
    r"(?:只有|就剩|还剩)?(?:[0-9一二两三四五六七八九十几]+)(?:分钟|小时)|课间|马上上课|"
    r"老师(?:给|说过)?|再?(?:帮我|带我|给我)|帮忙|一下(?:子)?|我想|麻烦|能不能|"
    r"(?:(?:哪|那|这)(?:一|几|个)?|第[一二三四五六七八九十几0-9]+)(?:门课|份|页|张|章|节|讲)|"
    r"一页|哪几页|一份|忘了|记不清|记得|是不是|能否|可以|基本没听|没听懂|没学过|不明白|卡在|"
    r"摸摸?(?:我的|一下我的|一下|个)?底|先测测|先诊断|测试一下|"
    r"复习|预习|突击|备考|考前|期中|期末|考试|测验|考核|要考|只考|不考|"
    r"范围|通知|大纲|原文|原页|出处|页码|定位|这里|哪里|在哪|里面|哪儿|"
    r"(?:课件|讲义|课本|教材|笔记|课堂|课程|资料|文件|pptx?|pdf)(?:上|里|中)?|"
    r"知识图谱|概念图|思维导图|复习卡片|闪卡|出题|道题|例题|"
    r"(?:找|查|搜)(?:不到|到了?|一下|下)|找找?|查查?|搜搜?|准备|过一遍|整理|画一?个?|生成|做一?个?|"
    r"怎么|如何|什么|意思|理解|解释(?:一下|下)?|能按|按着?|根据|按照|只用|只要|只看|"
    r"(?:我|你)?(?:有|给|看|提|问|发|举)(?:一?个|一?下)|你能用|(?:那|这)(?:套|篇|本|个|册)|"
    r"有点(?:不一样|像|不懂|忘|难|懵)|确认一下|具体|再(?=帮|看|给|讲|说)|"
    r"(?:(?:上|下|这|那)节课|上课|刚才|之前|刚刚|好像|到底|究竟|关于|部分|那个|这个|这段|那段|那块|这块|这部分|那部分)|"
    r"(?:有没有|有没|是否)?(?:提到|讲过|谈到|提过|包括|讲到|讲的|说过|写过|写的|看到|翻到|翻翻|翻下|找到)(?:过)?|"
    r"有没有|概念|最开始|最初|怎样|怎么写|怎么讲|指给|直接|告诉|发下|看下|看一看|看看|"
    r"(?:没|不|没太|不太|还没|都不|真的不)(?:听明白|听懂|太懂|搞懂|会|懂|明白|看懂|了解|理解)|"
    r"越看越|大白话|通俗|人话|糊涂|走神|救命|时候|来着|能否|一下子|"
    r"讲讲?|说说|现在连?|我连|下次|本次|这次|本学期|就要|还有|"
    r"[我的了吧吗嘛啊呢呀呗请先是把考在来只]", re.I)
WORD = re.compile(r"[\u3400-\u9fff]+|[a-z][a-z0-9]*|\d+[a-z]+")
SCOPE_PHRASES = ("考试范围", "期末范围", "复习范围", "考核范围", "考查范围", "期中范围",
                 "考试说明", "本次只考", "只考", "不考", "考点包括", "考试内容")
SCOPE = re.compile(r"(?:" + "|".join(SCOPE_PHRASES) + r")(?![虑察究])")
OLD = re.compile(r"去年|往年|上学期|上次考试|上届|上一届|上个学期|历年")
COPY_NAME = re.compile(r"副本|复制|重份|拷贝|\bcopy\b|[（(]\d+[）)]\s*\.[a-z0-9]+$", re.I)
CURRENT = re.compile(r"今年|这学期|本学期|本次|这次|本届|本期")
EXCLUDE = re.compile(r"不考(?![虑察究])|不在(?:本次)?(?:考试|考核)?范围|不(?:出|会出)题|不涉及|不要求|除外|不用复习|不包括")
TOC = re.compile(r"^(?:第.{1,10}[章节讲]\s*)?(?:目\s*录|提纲|课程安排|本章内容|学习目标|主要内容|大纲|参考文献|contents)", re.I)
DEFINITION = re.compile(r"定义|称为|是指|表示|例如|例题|当且仅当|若|条件|即为|又叫|满足|原理|其中|可得")
EXAM = re.compile(r"考试|考核|期中|期末|范围|备考|考点|复习|考前|补考|[要就天三四五六日]考")
SPAN = 400
# Never let a request for "X 的定义和例题" match just 定义 on an unrelated page.
MODIFIERS = frozenset(("判别", "定义", "公式", "计算", "推导", "条件", "证明", "原理",
                       "应用", "一道", "例子", "举例", "概述", "总结", "解答", "方法", "题目",
                       "解析", "知识点", "问题", "注意", "重点", "需要", "原句", "部分", "详细"))


def topics(text, course_name=""):
    """Strip conversational framing while preserving technical phrases."""
    line = unicodedata.normalize("NFKC", text[:2400]).casefold()
    for name in names_for(course_name):
        # A bare 里 is not a word boundary (傅里叶), only strip it as
        # a locative suffix of a course/material name.
        line = re.sub(re.escape(name) + r"(?:里面?|这门课)?", " ", line)
    terms = []
    for token in WORD.findall(FRAME.sub(" ", line)):
        if token.startswith("学习") and len(token) >= 4:
            token = token[2:]
        token = re.sub(r"^(?:和|及|跟|与)|(?:和|及|跟|与)$", "", token)
        if not 2 <= len(token) <= 40:
            continue
        # Preserve a compound, but allow two parts to appear separately.
        parts = re.split(r"(?<=[\u3400-\u9fff]{2})[和与及](?=[\u3400-\u9fff]{2})", token)
        if len(parts) == 1 and len(token) > 4:
            parts = re.split(r"(?=判别$|定义$|计算$|公式$|推导$|证明$|条件$|原理$|应用$)", token)
        for part in [token, *parts]:
            if len(part) >= 2 and part not in MODIFIERS and part not in terms:
                terms.append(part)
    return terms[:6]


def qualifiers(text, terms):
    """D 触发器, T 触发器 and JK 触发器 must not point to the same page
    just because the course is full of examples about 触发器.
    """
    line = unicodedata.normalize("NFKC", text[:2400]).casefold()
    labels = []
    for term in terms:
        if not re.fullmatch(r"[\u3400-\u9fff]{2,40}", term):
            continue
        for prefix in re.findall(r"(?<![a-z0-9])([a-z]{1,3})[\s-]*" + term, line):
            if prefix not in ("ppt", "pdf"):
                labels.append(re.compile(r"(?<![a-z0-9])" + prefix + r"[\s-]*" + term))
    return labels


def needles(terms):
    # Chinese words frequently run together in requests. Retain full phrases,
    # then a few overlapping subphrases to tolerate omitted words.
    words = dict.fromkeys(terms)
    for term in terms:
        if term.isascii() or len(term) < 4:
            continue
        for width in (4, 3, 2):
            if width < len(term):
                for pos in (0, len(term)-width, (len(term)-width)//2):
                    part = term[pos:pos+width]
                    if part not in MODIFIERS:
                        words.setdefault(part, None)
    return list(words)[:12]


def excerpt(body, word="", size=SPAN):
    """The index discards Chinese inter-character spaces and can expand ß.
    Resolve a folded offset back to a one-based raw page position before use.
    """
    offset = 0
    if word and len(body) > size:
        folded = CJK_GAP.sub("", body).casefold()
        pos = folded.find(word)
        if pos > 0:
            if len(body) == len(folded) and not CJK_GAP.search(body):
                offset = pos
            else:
                # Most pages fit in one span and never need this mapping.
                for i, char in enumerate(body):
                    if CJK_GAP.match(body, i):
                        continue
                    if pos <= 0:
                        offset = i
                        break
                    pos -= len(char.casefold())
    start = max(0, min(offset - min(88, size//4), len(body)-size))
    return dict(start=start+1, excerpt=body[start:start+size])


def _rows(db, owner, cid, target, words, limit, *, allow_all=False, include_library=False):
    p = pages.c
    subject = courses.c.owner == owner
    if include_library and not cid:
        subject = or_(subject, Asset.course_id.is_(None))
    stmt = select(Asset.id, Asset.name, Asset.course_id, p.page, p.body, p.ocr, documents.c.state).select_from(Asset).outerjoin(
        courses, courses.c.id == Asset.course_id).join(documents, documents.c.asset_id == Asset.id).join(
        pages, p.asset_id == Asset.id).where(
        Asset.owner == owner, subject, ~Asset.internal_snapshot, ready())
    if cid:
        stmt = stmt.where(Asset.course_id == cid)
    if target:
        stmt = stmt.where(Asset.id == target)
    if words:
        # The GIN prefilter is a superset. Pending and oversized pages still
        # participate, so migration progress can never change the result.
        if all(len(w) > 1 and w[:2].isalnum() for w in words):
            keys = sorted({w[:2] for w in words} | {"*"})
            stmt = stmt.where(or_(p.pairs.is_(None), p.pairs.overlap(keys)))
        stmt = stmt.where(or_(*(func.strpos(p.folded, w) > 0 for w in words)))
        weight = sum(case((func.strpos(p.folded, w) > 0, min(len(w), 12)), else_=0) for w in words)
        stmt = stmt.order_by(weight.desc())
    elif not (allow_all and cid):
        return []
    stmt = stmt.order_by(case((func.length(p.body).between(36, 1800), 0), else_=1),
                         p.page, Asset.name, Asset.id).limit(limit)
    return db.execute(stmt).all()


def _entry(row, page, role):
    return dict(_id=row.id, material=row.id.replace("-", "")[:12], name=row.name,
                state=row.state, role=role, pages=[dict(page=row.page, **page, **({"ocr": True} if row.ocr else {}))])


def book_neighborhood(db, owner, course, asset_id, terms, *, anchors=(), radius=5, labels=()):
    """Spend a separate shortlist per book. Retrieve the actual adjacent pages,
    not just other matches, so a continuation with no topic text can survive."""
    numbers = set(anchors)
    if labels:
        # Page extraction may leave a gap between 第 and a digit. Reserve
        # exact exercise identifiers before the general top-16 topic budget.
        compact = func.replace(pages.c.folded, " ", "")
        labels = [func.strpos(compact, label) > 0 for label in labels]
        numbers.update(db.scalars(select(pages.c.page)
            .join(documents).join(Asset, Asset.id == pages.c.asset_id)
            .where(Asset.owner == owner, Asset.course_id == course, ~Asset.internal_snapshot,
                   Asset.id == asset_id, ready(), or_(*labels)).order_by(pages.c.page).limit(16)))
    if terms:
        for row in _rows(db, owner, course, asset_id, list(terms)[:16], 16):
            numbers.add(row.page)
    if not numbers:
        return {}, []
    selected = {i for n in numbers for i in range(max(n - radius, 1), n + radius + 1)}
    rows = db.execute(select(pages.c.page, pages.c.body, pages.c.ocr)
        .join(documents).join(Asset, Asset.id == pages.c.asset_id)
        .where(Asset.owner == owner, Asset.course_id == course, ~Asset.internal_snapshot,
               Asset.id == asset_id, pages.c.page.in_(selected), ready()).order_by(pages.c.page)).all()
    return {r.page: r.body for r in rows}, [r.page for r in rows if r.ocr]


def range_notice(text):
    """A short exam announcement may guide a choice, but cannot teach a topic."""
    clean = CJK_GAP.sub("", text)
    return bool(SCOPE.search(clean) and (EXCLUDE.search(clean) or
        re.search(r"只考(?![虑察究])|考点包括|考试内容|范围.{0,3}[:：为是]", clean)))


def _scope(db, owner, cid, target, ref=None):
    """Prefer in-document announcements over syllabus-like filenames.
    An exclusion or a past exam never supplies the topic for an open goal.
    """
    ranked = []
    for row in _rows(db, owner, cid, ref["asset_id"] if ref else target, SCOPE_PHRASES, 32):
        if ref and row.page != ref["page"]:
            continue
        folded = CJK_GAP.sub("", row.body).casefold()
        found = SCOPE.search(folded)
        if not found:
            continue
        span = excerpt(row.body, found[0])
        # A current clause and last year's exclusions often share the same
        # page. Keep exact raw offsets so the decision can reverify its digest.
        if OLD.search(row.body) and (now := CURRENT.search(row.body)):
            end = OLD.search(row.body, now.end())
            sample = row.body[now.start():end.start() if end else None]
            if not (current_hit := SCOPE.search(sample)):
                continue
            span = excerpt(sample, current_hit[0])
            span["start"] += now.start()
        sample = CJK_GAP.sub("", span["excerpt"])
        if row.ocr and not re.search(r"考试|期末|期中|本次|考核|复习范围", sample + row.name):
            continue
        if OLD.search(row.name) or OLD.search(sample) and not CURRENT.search(sample):
            continue
        if not (re.search(r"只考(?![虑察究])|本次.{0,9}不考(?![虑察究])|范围.{0,3}[:：为是]|考点包括|考试内容", sample)
                or SCOPE.search(row.name) or (CURRENT.search(sample) and SCOPE.search(sample))):
            continue
        score = 4*bool(CURRENT.search(sample)) + 4*bool(re.search("只考", sample)) + 2*bool(EXCLUDE.search(sample))
        score += bool(SCOPE.search(row.name))
        ranked.append((score, row, span, sample))
    if not ranked:
        return None, []
    _, row, span, sample = max(ranked, key=lambda x: x[0])
    included = re.search(r"只考(?![虑察究])|考点包括", sample) or re.search(
        r"考试内容|(?:考试|期末|复习|考核|考查|期中)范围", sample)
    terms = []
    if included and not EXCLUDE.search(sample[:included.start()]):
        positive = EXCLUDE.split(sample[included.end():], 1)[0]
        positive = re.split(r"[。；;!?！？]", positive, maxsplit=1)[0]
        terms = topics(re.sub(r"^(?:包括|是|为|有)", "", positive))
    return _entry(row, span, "scope"), terms[:3]


def _match(terms, words, text):
    exact = [word for word in terms if word in text]
    if exact:
        return max(exact, key=len), True
    # A two-character fragment in an unknown four-character term is a
    # coincidence too often to send the student straight to that page.
    partial = [w for w in words if len(w) >= 3 and w in text]
    return (max(partial, key=len), False) if partial else ("", False)


def shared_phrases(terms, quote):
    """Allow an answer to consult a related page when independent parts of
    a longer spoken question occur together, e.g. 时间差 and 广义平稳.
    A single approximate substring can never authorize an exact page lookup.
    """
    sample = CJK_GAP.sub("", quote).casefold()
    for term in terms:
        if not 6 <= len(term) <= 40 or term.isascii():
            continue
        # Longest disjoint spans, anchored in a single bounded excerpt.
        pieces, start = [], 0
        while start <= len(term) - 3:
            for end in range(len(term), start+2, -1):
                part = term[start:end]
                if part in sample and part not in MODIFIERS and part not in pieces:
                    pieces.append(part)
                    start = end
                    break
            else:
                start += 1
        if len(pieces) >= 2 and sum(map(len, pieces)) * 5 >= len(term) * 3:
            return pieces
    return []


def _rank(row, terms, words):
    folded = CJK_GAP.sub("", row.body).casefold()
    if not folded.strip():
        return None
    anchor, exact = _match(terms, words, folded)
    if terms and not anchor:
        return None
    span = excerpt(row.body, anchor) if anchor and len(row.body) > SPAN else dict(
        start=1, excerpt=row.body[:SPAN])
    sample = CJK_GAP.sub("", span["excerpt"]).casefold()
    if anchor and anchor not in sample:
        return None
    if range_notice(sample):
        return None
    score = -3 if row.ocr else 0
    if terms:
        score += sum(min(len(w), 8) * 4 for w in terms if w in sample)
        score += min(12, sum(len(w) for w in words if w not in terms and w in sample))
        score += 2 * min(3, sample.count(anchor))
        score += 4 * (anchor in sample[:32]) + 3 * (anchor in row.name.casefold())
    score += 6 * bool(DEFINITION.search(sample)) + min(5, len(sample)//22)
    score -= 16 * bool(TOC.search(sample)) + 10 * (len(sample) < 18)
    score -= 8 * bool(OLD.search(row.name))
    score -= 5 * (row.page == 1 and len(sample) < 70)
    score -= 4 * (sample.count("…") > 3 or sample.count("..") > 3)
    role = ("topic" if exact else "related") if terms else "preview"
    if role == "topic" and TOC.search(sample):
        role = "outline"
    return score, _entry(row, span, role), sample


def retrieve(db, owner, cid, text, *, course_name="", target=None, limit=4,
             include_scope=None, allow_preview=False, terms=None, scope_ref=None):
    """Rank pages, not filenames. Each result is one verifiable source span.

    With cid=None only a specific topic may be searched, across the current
    student's courses. Never infer a course from a score or a default preview.
    """
    terms = topics(text, course_name) if terms is None else terms
    if include_scope is None:
        include_scope = bool(EXAM.search(text))
    scope, included = _scope(db, owner, cid, target, scope_ref) if cid and include_scope else (None, [])
    labels = qualifiers(text, terms)
    if not terms and included:
        terms = included
    words = terms
    rows = _rows(db, owner, cid, target, words, 72, allow_all=allow_preview)
    if not rows and terms:
        words = needles(terms)
        if words != terms:
            rows = _rows(db, owner, cid, target, words, 72)
    scored = []
    for row in rows:
        candidate = _rank(row, terms, words)
        if candidate and labels and not any(label.search(candidate[2]) for label in labels):
            continue
        if candidate:
            scored.append(candidate)
    if any(doc["role"] == "topic" for _,doc,_ in scored):
        scored = [x for x in scored if x[1]["role"] != "outline"]
    seen = set()
    result = []
    # Equal content and equal scores should not pin a page to a duplicate
    # merely because the excerpt occurs earlier in a trimmed copy.
    for _, entry, sample in sorted(scored, key=lambda item: (-item[0], bool(COPY_NAME.search(item[1]["name"])))):
        if scope and scope["_id"] == entry["_id"] and entry["pages"][0]["page"] == scope["pages"][0]["page"]:
            continue
        fingerprint = hashlib.sha256(re.sub(r"\s+", "", sample).encode()).digest()
        if fingerprint in seen:
            continue
        result.append(entry)
        seen.add(fingerprint)
        if len(result) >= max(1, limit - bool(scope)):
            break
    if scope:
        result.append(scope)
    return result[:limit]
