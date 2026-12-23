"""Immutable 0033 schema. Store references to old work, never copies of private answers."""
import sqlalchemy as sa

from .db import Base


def scope():
    return (sa.Column("run_id", sa.ForeignKey("agent_runs.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("owner", sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False))


native_detail = sa.Table(
    "native_grade_details", Base.metadata, *scope(),
    sa.Column("data", sa.JSON, nullable=False),
)

decisions = sa.Table(
    "teaching_decisions", Base.metadata, *scope(),
    sa.Column("course_id", sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False),
    sa.Column("source", sa.JSON, nullable=False),
    sa.Column("operation", sa.JSON, nullable=False),
    sa.Column("dependencies", sa.JSON, nullable=False),
    sa.Column("stage", sa.String(16), nullable=False),
    sa.Column("revision", sa.Integer, nullable=False),
    sa.Column("exercise", sa.JSON, nullable=False),
    sa.Column("replies", sa.JSON, nullable=False),
    sa.Column("at_ms", sa.BigInteger, nullable=False),
    sa.Index("ix_teaching_decisions_owner", "owner", "course_id", "at_ms"),
)

tables = native_detail, decisions
