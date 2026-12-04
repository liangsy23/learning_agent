"""Desktop management metadata; keep the original classroom migration snapshots stable."""

import sqlalchemy as sa

from .db import Base
from . import workspace_schema  # Register note targets before revision history.

term_settings = sa.Table(
    "term_settings", Base.metadata,
    sa.Column("term_id", sa.ForeignKey("terms.id", ondelete="CASCADE"), primary_key=True),
    sa.Column("starts_on", sa.Date),
    sa.Column("teaching_weeks", sa.Integer, nullable=False),
)
course_settings = sa.Table(
    "course_settings", Base.metadata,
    sa.Column("course_id", sa.ForeignKey("courses.id", ondelete="CASCADE"), primary_key=True),
    sa.Column("teacher", sa.String(120), nullable=False),
    sa.Column("location", sa.String(120), nullable=False),
)
note_revisions = sa.Table(
    "note_revisions", Base.metadata,
    sa.Column("id", sa.String(36), primary_key=True),
    sa.Column("owner", sa.ForeignKey("users.id"), nullable=False, index=True),
    sa.Column("note_id", sa.ForeignKey("workspace_notes.id", ondelete="CASCADE"), nullable=False),
    sa.Column("revision", sa.Integer, nullable=False),
    sa.Column("title", sa.String(200), nullable=False),
    sa.Column("content", sa.Text, nullable=False),
    sa.Column("created", sa.BigInteger, nullable=False),
    sa.UniqueConstraint("note_id", "revision"),
)
tables = (term_settings, course_settings, note_revisions)
