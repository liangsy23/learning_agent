"""Owned semester/course management, independent of whether any lessons exist."""

from datetime import date, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError

from .auth import Db, Principal
from .advice_policy import lock_owner
from .advice_schema import schedule as lessons
from .classroom import owned
from .classroom_schema import courses, terms
from .desktop_schema import course_settings, term_settings
from .workspace_schema import notes
from .study_storage import course_styles

router = APIRouter(prefix="/api/classroom")


class TermBody(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    starts_on: date | None = None
    teaching_weeks: int = Field(default=20, ge=1, le=52)

    @field_validator("name")
    @classmethod
    def name_valid(cls, value):
        if not value.strip() or "\x00" in value:
            raise ValueError("名称不能为空")
        return value.strip()

    @field_validator("starts_on")
    @classmethod
    def monday(cls, value):
        if value and value.weekday() != 0:
            raise ValueError("请选择第一教学周的周一")
        return value


class CourseBody(BaseModel):
    term_id: UUID
    name: str = Field(min_length=1, max_length=120)
    teacher: str = Field(default="", max_length=120)
    location: str = Field(default="", max_length=120)

    @field_validator("name", "teacher", "location")
    @classmethod
    def text_valid(cls, value, info):
        if "\x00" in value or (info.field_name == "name" and not value.strip()):
            raise ValueError("文本无效")
        return value.strip()


def commit(db):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "同一学期已有同名课程，或已有同名学期")


@router.get("/terms")
def list_terms(user: Principal, db: Db):
    rows = db.execute(select(terms, term_settings.c.starts_on, term_settings.c.teaching_weeks)
                      .outerjoin(term_settings, term_settings.c.term_id == terms.c.id)
                      .where(terms.c.owner == user.id).order_by(terms.c.name.desc())).mappings()
    result = []
    for row in rows:
        start = row.starts_on
        inferred = False
        if start is None:
            lesson = db.execute(select(lessons.c.starts, lessons.c.teaching_week)
                                .join(courses, courses.c.id == lessons.c.course_id)
                                .where(courses.c.term_id == row.id, lessons.c.owner == user.id,
                                       lessons.c.teaching_week.is_not(None))
                                .order_by(lessons.c.starts).limit(1)).first()
            if lesson:
                day = datetime.fromtimestamp(lesson.starts, ZoneInfo("Asia/Shanghai")).date()
                start = day - timedelta(days=day.weekday(), weeks=lesson.teaching_week - 1)
                inferred = True
        result.append({"id": row.id, "name": row.name, "starts_on": start,
                       "teaching_weeks": row.teaching_weeks or 20, "inferred": inferred})
    return result


@router.post("/terms", status_code=201)
def create_term(body: TermBody, user: Principal, db: Db):
    lock_owner(db, user.id)
    if db.scalar(select(terms.c.id).where(terms.c.owner == user.id, terms.c.name == body.name)):
        raise HTTPException(409, "已有同名学期")
    key = str(uuid4())
    db.execute(terms.insert().values(id=key, owner=user.id, name=body.name))
    db.execute(term_settings.insert().values(term_id=key, starts_on=body.starts_on,
                                           teaching_weeks=body.teaching_weeks))
    commit(db)
    return {"id": key, **body.model_dump()}


@router.put("/terms/{key}")
def edit_term(key: UUID, body: TermBody, user: Principal, db: Db):
    lock_owner(db, user.id)
    row = owned(db, terms, key, user.id, True)
    if db.scalar(select(terms.c.id).where(terms.c.owner == user.id, terms.c.name == body.name,
                                         terms.c.id != row.id)):
        raise HTTPException(409, "已有同名学期")
    db.execute(update(terms).where(terms.c.id == row.id).values(name=body.name))
    db.execute(insert(term_settings).values(term_id=row.id, starts_on=body.starts_on,
                                           teaching_weeks=body.teaching_weeks)
               .on_conflict_do_update(index_elements=[term_settings.c.term_id],
                                     set_={"starts_on": body.starts_on, "teaching_weeks": body.teaching_weeks}))
    commit(db)
    return {"id": row.id, **body.model_dump()}


@router.get("/courses")
def list_courses(user: Principal, db: Db):
    rows = db.execute(select(courses, terms.c.name.label("term"),
                             course_settings.c.teacher, course_settings.c.location,
                             course_styles.c.category, course_styles.c.cover)
                      .join(terms, terms.c.id == courses.c.term_id)
                      .outerjoin(course_settings, course_settings.c.course_id == courses.c.id)
                      .outerjoin(course_styles, course_styles.c.course_id == courses.c.id)
                      .where(courses.c.owner == user.id).order_by(terms.c.name.desc(), courses.c.name)).mappings()
    result = []
    for row in rows:
        last = db.execute(select(lessons.c.teacher, lessons.c.location)
                          .where(lessons.c.course_id == row.id, lessons.c.owner == user.id)
                          .order_by(lessons.c.starts.desc()).limit(1)).first()
        result.append({"id": row.id, "name": row.name, "term_id": row.term_id, "term": row.term,
                       "category": row.category or "", "cover": row.cover or "",
                       "teacher": row.teacher if row.teacher is not None else (last.teacher if last else ""),
                       "location": row.location if row.location is not None else (last.location if last else "")})
    return result


@router.post("/courses", status_code=201)
def create_course(body: CourseBody, user: Principal, db: Db):
    lock_owner(db, user.id)
    term = owned(db, terms, body.term_id, user.id)
    if db.scalar(select(courses.c.id).where(courses.c.term_id == term.id, courses.c.name == body.name)):
        raise HTTPException(409, "该学期已有同名课程")
    key = str(uuid4())
    db.execute(courses.insert().values(id=key, owner=user.id, term_id=term.id, name=body.name))
    db.execute(course_settings.insert().values(course_id=key, teacher=body.teacher, location=body.location))
    commit(db)
    return {"id": key, **body.model_dump(mode="json"), "term": term.name}


@router.put("/courses/{key}")
def edit_course(key: UUID, body: CourseBody, user: Principal, db: Db):
    lock_owner(db, user.id)
    row = owned(db, courses, key, user.id, True)
    term = owned(db, terms, body.term_id, user.id)
    if db.scalar(select(courses.c.id).where(courses.c.term_id == term.id, courses.c.name == body.name,
                                           courses.c.id != row.id)):
        raise HTTPException(409, "该学期已有同名课程")
    db.execute(update(courses).where(courses.c.id == row.id).values(name=body.name, term_id=term.id))
    for note in db.execute(select(notes.c.id, notes.c.source).where(notes.c.owner == user.id)).mappings():
        if note.source.get("course_id") == row.id:
            db.execute(notes.update().where(notes.c.id == note.id)
                       .values(source={**note.source, "course": body.name}))
    db.execute(insert(course_settings).values(course_id=row.id, teacher=body.teacher, location=body.location)
               .on_conflict_do_update(index_elements=[course_settings.c.course_id],
                                     set_={"teacher": body.teacher, "location": body.location}))
    commit(db)
    return {"id": row.id, **body.model_dump(mode="json"), "term": term.name}


class CourseStyle(BaseModel):
    category: str = Field(default="", max_length=40)
    cover: str = Field(default="", pattern=r"^[a-z]{0,32}$")


@router.put("/courses/{key}/style")
def choose_style(key: UUID, body: CourseStyle, user: Principal, db: Db):
    row = owned(db, courses, key, user.id, True)
    values = dict(category=body.category.strip(), cover=body.cover)
    db.execute(insert(course_styles).values(course_id=row.id, **values)
               .on_conflict_do_update(index_elements=[course_styles.c.course_id], set_=values))
    db.commit()
    return dict(id=row.id, **values)


@router.get("/courses/{key}/products")
def course_products(key: UUID, user: Principal, db: Db):
    """Return owner-visible work with an explicit course link, even if follow-up was dismissed."""
    from uuid import uuid5, NAMESPACE_URL
    from .workbook_sync import books
    from .workspace_methods import visible, describe
    from .agent_schema import method_cards, runs, messages, conversations, readable_payload

    course = owned(db, courses, key, user.id)
    results = []
    # Avoid reading large notebooks into memory. Only their title and task labels are needed.
    for row in db.execute(select(books.c.id, books.c.name, books.c.updated,
            books.c.content["assignment"]["number"].as_string().label("number"),
            books.c.content["assignment"]["question"].as_string().label("question"))
            .where(books.c.owner == user.id, books.c.content["courseId"].as_string() == course.id)):
        title = " · ".join(dict.fromkeys(v for v in (row.number, row.name, row.question) if v))
        results.append(dict(kind="book", id=row.id, title=title[:300],
                            updated=int(row.updated.timestamp() * 1000)))
    cards = method_cards.c
    trials = visible(user.id).where(cards.method == "visual",
        cards.state["placement"]["course_id"].as_string() == course.id)
    for row in db.execute(trials).mappings():
        saved = describe(row)
        results.append(dict(kind="wave", id=row.id, title=saved.get("topic") or saved["state"].get("origin")
                            or "电压反射试算", state=saved["state"], updated=row.updated,
                            conversation=row.conversation_id))
    # Reports may have been explicitly collected into a different course.
    collected = set(db.scalars(select(notes.c.id).where(notes.c.owner == user.id,
                    notes.c.source["course_id"].as_string() == course.id)))
    query = select(messages.c.id, runs.c.conversation_id, runs.c.text, runs.c.updated,
                   readable_payload()["source"]["course_id"].as_string().label("course"),
                   readable_payload()["research_topic"].as_string().label("topic")).join_from(
        runs, messages, messages.c.run_id == runs.c.id).join(
        conversations, conversations.c.id == runs.c.conversation_id).where(
            runs.c.capability == "deep_research", runs.c.owner == user.id, conversations.c.owner == user.id,
            ~conversations.c.archived, messages.c.conversation_id == runs.c.conversation_id,
            messages.c.role == "assistant", runs.c.state == "completed")
    for row in db.execute(query):
        saved_key = str(uuid5(NAMESPACE_URL, f"alan-collected:{user.id}:{row.id}:None:{course.id}"))
        if row.course == course.id or saved_key in collected:
            results.append(dict(kind="report", id=row.id, conversation=row.conversation_id,
                           title=(row.topic or row.text or "研究报告")[:240], updated=row.updated))
    return sorted(results, key=lambda item: item["updated"], reverse=True)
