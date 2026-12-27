"""Read-only course resolution and verbatim page excerpts for a submitted question."""

from collections import Counter
import re

from fastapi import HTTPException
from sqlalchemy import and_, case, func, or_, select

from .classroom_schema import courses, lessons, terms as semesters
from .course_match import key, matches, names_for
from .db import Asset
from .lesson_schema import readings
from .library_index import normalize, ready
from .library_schema import documents, pages
from .study_retrieval import DEFINITION, MODIFIERS, TOC, excerpt, qualifiers, range_notice, topics

# Course hints are deliberately separate from evidence. A subject name alone
# never authorizes quoting an arbitrary page of a textbook.
SUBJECTS = (
    (
        r"高等数学|高数|微积分|数学分析|calculus",
        r"求导|导数|积分|微分|极限|链式法则|乘积法则|derivative|integral|∫|\blim\b",
    ),
    (r"线性代数|线代|linearalgebra", r"矩阵|行列式|特征值|特征向量|线性方程组|行最简形|matrix|determinant"),
)
SYNONYMS = (
    ("链式法则", "复合函数求导", "链式求导", "复合函数的导数", "chain rule"),
    ("乘积法则", "乘积求导", "积的导数", "积的求导法则", "product rule"),
    ("矩阵乘法", "矩阵相乘", "matrix multiplication"),
    ("矩阵求逆", "逆矩阵", "inverse matrix"),
    ("行列式", "determinant"),
    ("特征值", "特征根", "eigenvalue"),
)
BROAD = (
    ("求导", "导数", "求导法则", "derivative"),
    ("积分", "integral"),
    ("极限", "limit"),
    ("矩阵", "matrix"),
)
GENERIC = MODIFIERS | frozenset(
    """
    题干 讲解 思路 解题 作答 解法 使用 以下 求解 错误 结果 答案 过程 例子 应用 思考 题目 列举 原理 举例说明
    表达式 步骤 下列 解答 判断 分析 求出 知识 计算 假定 假设 已知 给定 说明 分别 举例 求值 随后 已知条件
    with does do work please example analyze what why how the and of to is find for in on are this from an
    explain solve given using answer calculate
""".split()
)
# Older schedules point at an unassigned slide deck via lessons.material_id.
# Deduplicate recurring lessons. A deck shared by several courses may be
# retrieved within those scopes, but cannot decide a course on its own.
_SCHEDULE = (
    select(lessons.c.owner, lessons.c.material_id, func.array_agg(lessons.c.course_id.distinct()).label("ids"))
    .where(~lessons.c.cancelled, lessons.c.material_id.is_not(None))
    .group_by(lessons.c.owner, lessons.c.material_id)
    .subquery()
)
_COURSE = func.coalesce(
    Asset.course_id, lessons.c.course_id, case((func.cardinality(_SCHEDULE.c.ids) == 1, _SCHEDULE.c.ids[1]))
)


def _catalog(db, owner):
    rows = db.execute(
        select(courses.c.id, courses.c.name, semesters.c.name.label("term"))
        .join(semesters, semesters.c.id == courses.c.term_id)
        .where(courses.c.owner == owner, semesters.c.owner == owner)
        .order_by(courses.c.name, semesters.c.name.desc(), courses.c.id)
    ).all()
    count = Counter(key(row.name) for row in rows)
    return {
        r.id: dict(
            course=r.name, term=r.term, name=(f"{r.name}（{r.term}）" if count[key(r.name)] > 1 else r.name)
        )
        for r in rows
    }


def course_options(db, owner, asset_id=None):
    catalog, _, _, attached = _scope(db, owner, None, asset_id)
    return [dict(id=cid, name=row["name"]) for cid, row in catalog.items() if not attached or cid in attached]


def loose_books(db, owner):
    """Offer an explicit, local selection. Never search across unassigned documents."""
    rows = db.execute(
        _visible(owner, Asset.id, Asset.name)
        .join(documents, documents.c.asset_id == Asset.id)
        .where(ready(), Asset.course_id.is_(None), Asset.lesson_id.is_(None), _SCHEDULE.c.ids.is_(None))
        .order_by(Asset.name, Asset.id)
    )
    return [dict(id=row.id, name=row.name) for row in rows]


def _visible(owner, *columns):
    return (
        select(*columns)
        .select_from(Asset)
        .outerjoin(lessons, lessons.c.id == Asset.lesson_id)
        .outerjoin(
            _SCHEDULE,
            and_(
                _SCHEDULE.c.owner == owner,
                _SCHEDULE.c.material_id == Asset.id,
                Asset.course_id.is_(None),
                Asset.lesson_id.is_(None),
            ),
        )
        .where(
            Asset.owner == owner,
            ~Asset.internal_snapshot,
            or_(
                Asset.lesson_id.is_(None),
                and_(
                    lessons.c.owner == owner,
                    ~lessons.c.cancelled,
                    or_(Asset.course_id.is_(None), lessons.c.course_id == Asset.course_id),
                ),
            ),
        )
    )


def _scope(db, owner, course_id, asset_id):
    catalog = _catalog(db, owner)
    cid = str(course_id) if course_id is not None else None
    aid = str(asset_id) if asset_id is not None else None
    if cid is not None and cid not in catalog:
        raise HTTPException(404, "课程不存在。")
    attached = []
    if aid is not None:
        row = db.execute(_visible(owner, _COURSE.label("cid"), _SCHEDULE.c.ids).where(Asset.id == aid)).first()
        if not row:
            raise HTTPException(404, "原资料不可用。")
        attached = [row.cid] if row.cid else row.ids or []
        if any(i not in catalog for i in attached):
            raise HTTPException(404, "原资料不可用。")
        if cid and attached and cid not in attached:
            raise HTTPException(409, "所选课程与原资料不一致，请重新选择。")
    return catalog, cid, aid, attached


def _clean(raw):
    # Keep a law or method intact when the question continues with an
    # instruction, e.g. “根据欧姆定律求电流” or “请解释牛顿第二定律并举例”.
    word = re.sub(r"^(?:试求|计算|分析|对比|讲解|比较|使用|应用|求出|证明|求(?!导(?!数))|用)(?=.{2})", "", raw)
    word = re.split(
        r"(?:并|再)(?:举例|说明|解释|分析|证明|求|计算)|"
        r"(?<=定律|法则|公式|定理|原理)(?:求|计算|推导|证明|说明|分析|解释)",
        word,
    )[0]
    if (
        2 <= len(word) <= 40
        and key(word) not in GENERIC
        and not word.isnumeric()
        and re.fullmatch(r"[\w][\w -]*", word)
        and not re.fullmatch(r"\d*(?:sin|cos|tan|exp|log|ln|lim|det|frac|sqrt|[xyz]|d[xyz])", word)
    ):
        return word


def question_terms(text):
    return list(dict.fromkeys(word for raw in topics(text) if (word := _clean(raw))))


def _terms(text, terms, catalog):
    names = {name for row in catalog.values() for name in names_for(row["course"])}
    explicit = [normalize(t).casefold() for t in terms[:12] if isinstance(t, str) and len(t) <= 60]
    text = text[:2400].casefold()
    joined = " ".join([text, *explicit])
    primary = []
    for group in SYNONYMS:
        if any(w in joined for w in group):
            primary.extend(group)
    broad = {alias for group in BROAD if any(w in joined for w in group) for alias in group}
    for raw in [*explicit, *topics(text)]:
        prefix = max((name for name in names if raw.startswith(name)), key=len, default="")
        word = _clean(raw[len(prefix) :])
        if word and key(word) not in names and word not in broad:
            primary.append(word)
    # Do not return unrelated derivative pages for a specific method, e.g.
    # the product rule. Preserve explicitly supplied terms inside longer ones.
    words = list(dict.fromkeys(primary))
    if not words:
        return sorted(broad)
    return [w for w in words if w in explicit or not any(w != other and w in other for other in words)][:16]


def _pages(owner, *columns):
    return (
        _visible(owner, *columns)
        .join(documents, documents.c.asset_id == Asset.id)
        .join(pages, pages.c.asset_id == Asset.id)
        .where(ready(), pages.c.page > 0)
    )


def _labels(text, words):
    # “D 触发器” and “JK 触发器” are distinct, but “对 x 求导” should
    # still match the ordinary derivative rule without the variable x.
    math = {word for group in SYNONYMS + BROAD for word in group}
    return list(dict.fromkeys(qualifiers(text, [w for w in words if w not in math])))[:8]


def _match(words, labels):
    # The index can be backfilled incrementally. A missing pair index must
    # never hide a page; the final decision is always a literal text match.
    p = pages.c
    pairs = {word[:2] for word in words}
    prefilter = (
        or_(p.pairs.is_(None), p.pairs.overlap(sorted(pairs | {"*"})))
        if all(pair.isalnum() for pair in pairs)
        else True
    )
    hits = [
        p.folded.regexp_match(r"(?<![a-z0-9])" + re.escape(word) + r"(?![a-z0-9])")
        if word.isascii()
        else func.strpos(p.folded, word) > 0
        for word in words
    ]
    weight = sum(case((hit, min(len(w), 12)), else_=0) for w, hit in zip(words, hits))
    qualified = or_(*(p.folded.regexp_match(label.pattern) for label in labels)) if labels else True
    return and_(prefilter, or_(*hits), qualified), weight


def resolve_course(db, owner, course_id: str | None, asset_id: str | None, text: str, terms: list[str]):
    catalog, cid, _, attached = _scope(db, owner, course_id, asset_id)
    if asset_id and not cid and not attached:
        return None
    if not cid and attached:
        if len(attached) > 1:
            return None
        cid = attached[0]
    if not cid and catalog:
        line = " ".join([text[:2400], *(t[:60] for t in terms[:12] if isinstance(t, str))]).casefold()
        ids = matches(catalog, text[:2400]) or matches(catalog, line)
        if len(ids) > 1 and len({key(catalog[i]["course"]) for i in ids}) == 1:
            qualified = {
                i for i in ids if len(key(catalog[i]["term"])) >= 2 and key(catalog[i]["term"]) in key(text)
            }
            ids = qualified or ids
        if not ids:
            ids = {
                i
                for name, hint in SUBJECTS
                if re.search(hint, line)
                for i, r in catalog.items()
                if re.search(name, key(r["course"]))
            }
        if not ids and (words := _terms(text, terms, catalog)):
            # No scores, upload order or excerpt count may break a tie. Only
            # fetch distinct course IDs until a single scope has been resolved.
            condition, _ = _match(words, _labels(text, words))
            ids = set(
                db.scalars(
                    _pages(owner, _COURSE).where(_COURSE.in_(list(catalog)), condition).distinct().limit(2)
                )
            )
        if len(ids) == 1:
            cid = next(iter(ids))
    return dict(id=cid, name=catalog[cid]["name"]) if cid else None


def _roles(db, owner, cid, candidates):
    roles = {}
    if not cid:
        return roles
    # A PDF can be either slides or a book. Prefer explicit, current lesson
    # selections over guesses based on its filename.
    stmt = (
        select(lessons.c.material_id, readings.c.sources)
        .outerjoin(readings, and_(readings.c.lesson_id == lessons.c.id, readings.c.owner == owner))
        .where(lessons.c.owner == owner, lessons.c.course_id == cid, ~lessons.c.cancelled)
        .order_by(lessons.c.starts)
    )
    for primary, sources in db.execute(stmt):
        if primary in candidates:
            roles.setdefault(primary, "slides")
        for source in sources or ():
            aid = source.get("material_id")
            if (
                aid not in candidates
                or source.get("file_revision") != aid
                or candidates[aid] != (source.get("course_at_capture"), source.get("lesson_at_capture"))
            ):
                continue
            roles[aid] = {"primary": "book", "supplement": "book", "slides": "slides"}.get(
                source["role"], "material"
            )
    return roles


def _kind(name):
    if re.search(r"\.pptx?$|课件|幻灯|讲义|slides?|lecture", name, re.I):
        return "slides"
    if re.search(r"教材|教科书|课本|教程|第.{1,3}版|textbook|book", name, re.I):
        return "book"
    return "material"


def material_sources(
    db, owner, course_id: str | None, asset_id: str | None, page: int | None, text: str, terms: list[str]
):
    catalog, cid, aid, _ = _scope(db, owner, course_id, asset_id)
    if not cid and not aid:
        return []
    words = _terms(text, terms, catalog)
    labels = _labels(text, words)
    p = pages.c
    base = _pages(owner, Asset.id, Asset.name, Asset.course_id, Asset.lesson_id, p.page, p.body)
    # Do not widen a missing course to an entire catalog, even when the
    # explicitly selected file happens to be assigned to a course.
    if cid:
        base = base.where(
            or_(
                _COURSE == cid,
                _SCHEDULE.c.ids.any_() == cid,
                and_(Asset.id == aid, _COURSE.is_(None), _SCHEDULE.c.ids.is_(None)),
            )
        )
    else:
        base = base.where(Asset.id == aid)
    found = []
    if aid and type(page) is int and 1 <= page <= 100000:
        pinned = db.execute(base.where(Asset.id == aid, p.page == page)).first()
        if pinned:
            found.append((pinned, True))
    if words:
        condition, weight = _match(words, labels)
        # A large textbook must not exhaust the shortlist before slides have
        # a chance to contribute. Rank within each file before limiting.
        position = func.row_number().over(partition_by=Asset.id, order_by=(weight.desc(), p.page))
        ranked = base.where(condition).add_columns(position.label("pos"), weight.label("weight")).subquery()
        rows = db.execute(
            select(ranked)
            .where(ranked.c.pos <= 4)
            .order_by(ranked.c.pos, ranked.c.weight.desc(), ranked.c.id)
            .limit(32)
        )
        found.extend((row, False) for row in rows)
    roles = _roles(db, owner, cid, {r.id: (r.course_id, r.lesson_id) for r, _ in found}) if found else {}
    scored = []
    for row, pinned in found:
        folded = normalize(row.body).casefold()
        if not folded:
            continue
        hits = [w for w in words if w in folded]
        if not pinned and (not hits or TOC.search(folded) or range_notice(folded)):
            continue
        label = next((m.group() for pattern in labels if (m := pattern.search(folded))), None)
        anchor = label or max(hits, key=len, default="")
        quote = excerpt(row.body, anchor, size=260)["excerpt"].strip()
        sample = normalize(quote).casefold()
        if not quote or (not pinned and anchor not in sample):
            continue
        score = sum(min(len(w), 12) for w in hits if w in sample)
        score += 2 * bool(DEFINITION.search(quote))
        source = dict(
            kind=roles.get(row.id, _kind(row.name)), asset=row.id, page=row.page, title=row.name, quote=quote
        )
        scored.append((pinned, score, source))
    scored.sort(key=lambda row: (not row[0], -row[1], row[2]["asset"], row[2]["page"]))
    result, seen, assets, kinds = [], set(), set(), set()

    def take(source):
        fingerprint = normalize(source["quote"]).casefold()
        if len(result) < 4 and fingerprint not in seen:
            seen.add(fingerprint)
            assets.add(source["asset"])
            kinds.add(source["kind"])
            result.append(source)

    if aid:
        selected = next((source for _, _, source in scored if source["asset"] == aid), None)
        if selected:
            take(selected)
    for kind in ("book", "slides"):
        if kind not in kinds:
            for _, _, source in scored:
                if source["kind"] == kind:
                    take(source)
                    if kind in kinds:
                        break
    for _, _, source in scored:
        if source["asset"] not in assets:
            take(source)
    for _, _, source in scored:
        take(source)
    return result
