"""Synthetic, private QA catalog. All changes are rolled back on exit."""

from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy.orm import Session

from learning.classroom_schema import courses, lessons, terms
from learning.db import Asset, User, engine, uid
from learning.ink_materials import course_options, loose_books, material_sources, question_terms, resolve_course
from learning.lesson_schema import readings
from learning.library_index import REVISION, normalize, page_pairs
from learning.library_schema import documents, pages


@pytest.fixture
def library():
    if (engine.url.host, engine.url.port) != ("127.0.0.1", 55437):
        pytest.skip("Use the isolated local PostgreSQL instance")
    with engine.connect() as conn:
        tx = conn.begin()
        try:
            with Session(bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False) as db:
                owner, other = uid(), uid()
                db.add_all(User(id=k, name=uid(), password_hash="no-login") for k in (owner, other))
                db.flush()
                semesters = {}

                def course(name, term="测试学期", user=owner):
                    if (user, term) not in semesters:
                        tid = semesters[user, term] = uid()
                        db.execute(terms.insert().values(id=tid, owner=user, name=term))
                    cid = uid()
                    db.execute(
                        courses.insert().values(id=cid, owner=user, term_id=semesters[user, term], name=name)
                    )
                    return cid

                def book(
                    cid, name, bodies, *, user=owner, internal=False, state="ready", rev=REVISION, lesson=None
                ):
                    aid = uid()
                    db.add(
                        Asset(
                            id=aid,
                            owner=user,
                            name=name,
                            size=1,
                            course_id=cid,
                            internal_snapshot=internal,
                            lesson_id=lesson,
                        )
                    )
                    db.flush()
                    db.execute(
                        documents.insert().values(asset_id=aid, revision=rev, state=state, attempts=1, after=0)
                    )
                    for page, body in bodies.items():
                        folded = normalize(body).casefold()
                        db.execute(
                            pages.insert().values(
                                asset_id=aid, page=page, body=body, folded=folded, pairs=page_pairs(folded)
                            )
                        )
                    return aid

                yield SimpleNamespace(db=db, owner=owner, other=other, course=course, book=book)
        finally:
            tx.rollback()


def test_catalog_authorization_and_ambiguity(library):
    lib = library
    db, me = lib.db, lib.owner
    math = lib.course("高等数学", "秋季")
    spring = lib.course("高等数学", "春季")
    algebra = lib.course("线性代数")
    foreign = lib.course("其他课程", user=lib.other)
    asset = lib.book(math, "本人的教材.pdf", {1: "求导法则"})
    hidden = lib.book(math, "内部快照.pdf", {1: "求导法则"}, internal=True)
    private = lib.book(foreign, "其他人.pdf", {1: "求导法则"}, user=lib.other)
    assert {i["id"]: i["name"] for i in course_options(db, me)} == {
        math: "高等数学（秋季）",
        spring: "高等数学（春季）",
        algebra: "线性代数",
    }
    assert resolve_course(db, me, None, None, "高数怎么求导", []) is None
    assert resolve_course(db, me, None, None, "求导", []) is None
    assert resolve_course(db, me, None, None, "春季高数怎么求导", [])["id"] == spring
    assert resolve_course(db, me, None, None, "计算矩阵乘法", [])["id"] == algebra
    assert resolve_course(db, me, None, asset, "线代", [])["id"] == math
    assert resolve_course(db, me, spring, None, "线代", [])["id"] == spring
    for cid, aid, status in [
        (foreign, None, 404),
        (math, hidden, 404),
        (None, private, 404),
        (spring, asset, 409),
    ]:
        with pytest.raises(HTTPException) as ex:
            resolve_course(db, me, cid, aid, "", [])
        assert ex.value.status_code == status
        with pytest.raises(HTTPException) as ex:
            material_sources(db, me, cid, aid, 1, "", [])
        assert ex.value.status_code == status


@pytest.mark.parametrize(
    "question, keyword",
    [
        ("请解释牛顿第二定律并举例", "牛顿第二定律"),
        ("根据欧姆定律求电流", "欧姆定律"),
        ("什么是机会成本", "机会成本"),
        ("How does photosynthesis work?", "Photosynthesis"),
    ],
)
def test_unique_evidence_and_natural_questions(library, question, keyword):
    lib = library
    db, me = lib.db, lib.owner
    assert question_terms(question) == [keyword.casefold()]
    cid = lib.course("专业基础")
    second = lib.course("综合训练")
    body = "引入 " + keyword + " 的基本定义。"
    source = lib.book(cid, "课本.pdf", {7: body}, state="partial")
    lib.book(second, "其他.pdf", {5: "举例说明，并计算。"})
    assert resolve_course(db, me, None, None, question, []) == dict(id=cid, name="专业基础")
    assert material_sources(db, me, cid, None, None, question, []) == [
        dict(kind="book", asset=source, page=7, title="课本.pdf", quote=body)
    ]
    lib.book(second, "另一本.pdf", {1: body})
    assert resolve_course(db, me, None, None, question, []) is None
    assert material_sources(db, me, None, None, None, question, []) == []


def test_distinct_sources_pin_and_verbatim(library):
    lib = library
    db, me = lib.db, lib.owner
    cid = lib.course("高等数学")
    wrong = lib.course("信息技术")
    assert resolve_course(db, me, None, None, "求导", [])["id"] == cid
    current = lib.book(cid, "习题.pdf", {3: "试求给定函数的导数。"})
    bodies = {i: "例题" * 220 + f"链 式 法 则的应用{i}。" + "说明" * 220 for i in range(1, 12)}
    book = lib.book(cid, "微积分教材.pdf", bodies)
    slides = lib.book(cid, "课件.pptx", {9: "复合函数求导需要分清内外层。"})
    lib.book(wrong, "其他课.pdf", {7: "链式法则"})
    question = "链式法则怎么用？"
    rows = material_sources(db, me, cid, current, 3, question, [])
    assert len(rows) == 4
    assert rows[0]["asset"] == current and rows[0]["page"] == 3
    assert {(r["asset"], r["kind"]) for r in rows} == {
        (current, "material"),
        (book, "book"),
        (slides, "slides"),
    }
    for row in rows:
        assert 0 < len(row["quote"]) <= 260
        if row["asset"] == book:
            assert "链 式 法 则" in row["quote"] and row["quote"] in bodies[row["page"]]
    assert material_sources(db, me, None, current, 3, question, []) == rows[:1]
    assert material_sources(db, me, None, current, 99, "", []) == []


def test_valid_indexes_only_and_specific_method(library):
    lib = library
    db, me = lib.db, lib.owner
    cid = lib.course("高等数学")
    question = "用乘积法则求导：x^2sin(x)"
    keywords = ["求导", "导数", "乘积法则", "求导法则"]
    current = lib.book(cid, "课堂.pdf", {3: "导数的定义。", 9: "乘积法则的证明。"})
    lib.book(cid, "旧版.pdf", {2: "乘积法则（旧版）"}, rev=REVISION - 1)
    lib.book(cid, "后台.pdf", {2: "乘积法则（未完成）"}, state="queued")
    lib.book(cid, "快照.pdf", {2: "乘积法则（快照）"}, internal=True)
    free = lib.book(None, "独立.pdf", {3: "乘积法则（未分类）"})
    rows = material_sources(db, me, cid, None, None, question, keywords)
    assert [(r["asset"], r["page"]) for r in rows] == [(current, 9)]
    pinned = material_sources(db, me, cid, free, 3, question, keywords)
    assert [r["asset"] for r in pinned] == [free, current]
    assert material_sources(db, me, None, free, None, question, keywords) == pinned[:1]


def test_reader_roles_and_cancelled_lesson(library):
    lib = library
    db, me = lib.db, lib.owner
    cid = lib.course("专业基础")
    for start, cancelled in [(10, True), (20, False)]:
        lid = uid()
        db.execute(
            lessons.insert().values(
                id=lid,
                owner=me,
                course_id=cid,
                starts=start,
                ends=start + 1,
                cancelled=cancelled,
                chapter="练习",
            )
        )
        slide = lib.book(None, "A.pdf", {1: f"勾股定理解题过程 {start}"}, lesson=lid)
        if cancelled:
            with pytest.raises(HTTPException) as exc:
                resolve_course(db, me, None, slide, "", [])
            assert exc.value.status_code == 404
    main = lib.book(cid, "B.pdf", {8: "勾股定理的一种证明"})
    db.execute(
        readings.insert().values(
            lesson_id=lid,
            owner=me,
            revision=1,
            sources=[
                dict(
                    role="primary",
                    material_id=main,
                    file_revision=main,
                    course_at_capture=cid,
                    lesson_at_capture=None,
                ),
                dict(
                    role="slides",
                    material_id=slide,
                    file_revision=slide,
                    course_at_capture=None,
                    lesson_at_capture=lid,
                ),
            ],
        )
    )
    assert resolve_course(db, me, None, slide, "", [])["id"] == cid
    rows = material_sources(db, me, cid, None, None, "勾股定理", [])
    assert [(r["asset"], r["kind"]) for r in rows] == [(main, "book"), (slide, "slides")]


def test_prefix_and_latin_word_boundaries(library):
    lib = library
    db, me = lib.db, lib.owner
    cid = lib.course("电路原理")
    other = lib.course("基础训练")
    selected = lib.book(cid, "A.pdf", {1: "D 触发器的定义", 2: "JK 触发器的定义"})
    lib.book(other, "B.pdf", {1: "JK 触发器的应用", 2: "costume"})
    assert resolve_course(db, me, None, None, "D触发器的定义", [])["id"] == cid
    rows = material_sources(db, me, cid, None, None, "D触发器的定义", [])
    assert [(r["asset"], r["page"]) for r in rows] == [(selected, 1)]
    assert resolve_course(db, me, None, None, "What is cost?", []) is None
    assert material_sources(db, me, other, None, None, "What is cost?", []) == []


@pytest.mark.parametrize("question", ["求导 x^2 + 3x", "高数求导法则", "对 x 求导", "求导数"])
def test_generic_derivative_and_formula_noise(library, question):
    lib = library
    cid = lib.course("高等数学")
    selected = lib.book(cid, "高数教材.pdf", {1: "一元一次方程 3x = 4", 2: "导数的基本定义"})
    rows = material_sources(lib.db, lib.owner, cid, None, None, question, ["求导", "导数", "求导法则"])
    assert [(r["asset"], r["page"]) for r in rows] == [(selected, 2)]


def test_unassigned_legacy_slides_repeated_and_shared(library):
    lib = library
    db, me = lib.db, lib.owner
    first, second, third = [lib.course(name) for name in ("大学物理", "实验基础", "近现代史")]
    slide = lib.book(None, "01.pdf", {3: "牛顿第二定律的应用"})

    def schedule(course, start, cancelled=False):
        db.execute(
            lessons.insert().values(
                id=uid(),
                owner=me,
                course_id=course,
                starts=start,
                ends=start + 1,
                cancelled=cancelled,
                chapter="课堂测试",
                material_id=slide,
            )
        )

    schedule(first, 1)
    schedule(first, 2)
    schedule(second, 3, True)
    assert course_options(db, me, slide) == [dict(id=first, name="大学物理")]
    assert loose_books(db, me) == []
    assert resolve_course(db, me, None, slide, "", [])["id"] == first
    assert resolve_course(db, me, None, None, "牛顿第二定律", [])["id"] == first
    rows = material_sources(db, me, first, None, None, "牛顿第二定律", [])
    assert len(rows) == 1 and rows[0]["kind"] == "slides"
    schedule(second, 4)
    assert resolve_course(db, me, None, slide, "", []) is None
    assert resolve_course(db, me, None, None, "牛顿第二定律", []) is None
    assert material_sources(db, me, second, slide, 3, "", []) == rows
    assert material_sources(db, me, third, None, None, "牛顿第二定律", []) == []
    with pytest.raises(HTTPException) as exc:
        resolve_course(db, me, third, slide, "", [])
    assert exc.value.status_code == 409


def test_only_selected_unassigned_book_in_scope(library):
    lib = library
    db, me = lib.db, lib.owner
    physics = lib.course("大学物理")
    text = "欧姆定律"
    lib.book(physics, "教材.pdf", {3: text})
    for opts in (dict(user=lib.other), dict(internal=True), dict(rev=REVISION - 1)):
        lib.book(None, "隐藏.pdf", {3: text}, **opts)
    a = lib.book(None, "A.pdf", {1: text})
    b = lib.book(None, "B.pdf", {1: text})
    assert loose_books(db, me) == [dict(id=a, name="A.pdf"), dict(id=b, name="B.pdf")]
    assert resolve_course(db, me, None, a, text, []) is None
    assert [s["asset"] for s in material_sources(db, me, None, a, None, text, [])] == [a]
    assert [s["asset"] for s in material_sources(db, me, physics, a, None, text, [])][0] == a
