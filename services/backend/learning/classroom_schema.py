"""Phase 2 initial schema. Keep this snapshot stable for revision 0002."""

import sqlalchemy as sa

from .db import Base


def table(name, *columns):
    return sa.Table(
        name,
        Base.metadata,
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner", sa.ForeignKey("users.id"), nullable=False, index=True),
        *columns,
    )


def ref(name, target, nullable=False):
    return sa.Column(name, sa.ForeignKey(target + ".id"), nullable=nullable)


def field(name, kind):
    return sa.Column(name, kind, nullable=False)


terms = table(
    "terms", field("name", sa.String(120)), sa.UniqueConstraint("owner", "name")
)
courses = table(
    "courses",
    ref("term_id", "terms"),
    field("name", sa.String(120)),
    sa.UniqueConstraint("term_id", "name"),
)
lessons = table(
    "lessons",
    ref("course_id", "courses"),
    field("starts", sa.BigInteger),
    field("ends", sa.BigInteger),
    field("cancelled", sa.Boolean),
    ref("material_id", "assets", True),
    field("chapter", sa.String(240)),
    sa.UniqueConstraint("course_id", "starts"),
)
recordings = table(
    "recordings",
    ref("lesson_id", "lessons"),
    field("size", sa.Integer),
    field("received", sa.Integer),
    field("sha256", sa.String(64)),
    field("status", sa.String(32)),
    sa.Column("segments", sa.JSON),
    sa.Column("evidence", sa.JSON),
    sa.Column("error", sa.String(180)),
)
tables = (terms, courses, lessons, recordings)

personal_evidence = table(
    "personal_evidence",
    ref("recording_id", "recordings"),
    field("segment", sa.Integer),
    field("kind", sa.String(32)),
    sa.UniqueConstraint("recording_id", "segment", "kind"),
)
