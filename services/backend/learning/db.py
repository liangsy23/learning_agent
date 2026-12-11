import os
from datetime import datetime
from uuid import uuid4

from sqlalchemy import DateTime, ForeignKey, String, create_engine, false
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


def uid():
    return str(uuid4())


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    password_hash: Mapped[str]


class Session(Base):
    __tablename__ = "sessions"
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    expires: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    persistent: Mapped[bool] = mapped_column(default=False, server_default=false())


class Asset(Base):
    __tablename__ = "assets"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(240))
    size: Mapped[int]
    internal_snapshot: Mapped[bool] = mapped_column(default=False, server_default=false())
    course_id: Mapped[str | None] = mapped_column(
        ForeignKey("courses.id", name="fk_assets_course", ondelete="SET NULL")
    )
    lesson_id: Mapped[str | None] = mapped_column(
        ForeignKey(
            "lessons.id", name="fk_assets_lesson", ondelete="SET NULL", use_alter=True
        )
    )


class Binding(Base):
    __tablename__ = "runtime_bindings"
    owner: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    qwenpaw: Mapped[str] = mapped_column(unique=True)
    deeptutor: Mapped[str] = mapped_column(unique=True)
    tool_digest: Mapped[str] = mapped_column(String(64), unique=True)


engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
sessions = sessionmaker(engine, expire_on_commit=False)


def database():
    with sessions() as session:
        yield session
