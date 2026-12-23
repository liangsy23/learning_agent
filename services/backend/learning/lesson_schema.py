"""Additive classroom records (0031). Keep this snapshot immutable.

Asset references inside a snapshot are *not* foreign keys: removing a file
must not destroy the student's original tap or prevent removal. Re-read the
current asset and assignment before projecting any location.
"""
import sqlalchemy as sa

from .db import Base


def scope():
    return (sa.Column("lesson_id", sa.ForeignKey("lessons.id", ondelete="CASCADE"), nullable=False),
            sa.Column("owner", sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False))


marks = sa.Table(
    "lesson_marks", Base.metadata,
    sa.Column("id", sa.String(36), primary_key=True),
    *scope(),
    sa.Column("recording_id", sa.ForeignKey("recordings.id", ondelete="CASCADE")),
    sa.Column("offset_ms", sa.BigInteger),
    sa.Column("original", sa.JSON, nullable=False),
    sa.Column("position", sa.JSON, nullable=False),
    sa.Column("revision", sa.Integer, nullable=False),
    sa.Column("created", sa.BigInteger, nullable=False),
    sa.Index("ix_lesson_marks_owner", "owner", "lesson_id", "created"),
)

readings = sa.Table(
    "lesson_readings", Base.metadata,
    *scope(),
    sa.Column("sources", sa.JSON, nullable=False),
    sa.Column("revision", sa.Integer, nullable=False),
    sa.PrimaryKeyConstraint("lesson_id"),
)

requirements = sa.Table(
    "requirement_versions", Base.metadata,
    *scope(),
    sa.Column("version", sa.String(64), nullable=False),
    sa.Column("claims", sa.JSON, nullable=False),
    sa.Column("confirmed", sa.JSON, nullable=False),
    sa.Column("created", sa.BigInteger, nullable=False),
    sa.PrimaryKeyConstraint("lesson_id", "version"),
)

actions = sa.Table(
    "lesson_actions", Base.metadata,
    *scope(),
    sa.Column("mark_id", sa.ForeignKey("lesson_marks.id", ondelete="CASCADE"), nullable=False),
    sa.Column("request_id", sa.String(36), nullable=False),
    sa.Column("fingerprint", sa.String(64), nullable=False),
    sa.Column("receipt", sa.JSON, nullable=False),
    sa.PrimaryKeyConstraint("owner", "request_id"),
)

tables = (marks, readings, requirements, actions)
