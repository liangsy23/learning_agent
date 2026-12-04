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
                             course_settings.c.teacher, course_settings.c.location)
                      .join(terms, terms.c.id == courses.c.term_id)
                      .outerjoin(course_settings, course_settings.c.course_id == courses.c.id)
                      .where(courses.c.owner == user.id).order_by(terms.c.name.desc(), courses.c.name)).mappings()
    result = []
    for row in rows:
        last = db.execute(select(lessons.c.teacher, lessons.c.location)
                          .where(lessons.c.course_id == row.id, lessons.c.owner == user.id)
                          .order_by(lessons.c.starts.desc()).limit(1)).first()
        result.append({"id": row.id, "name": row.name, "term_id": row.term_id, "term": row.term,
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
