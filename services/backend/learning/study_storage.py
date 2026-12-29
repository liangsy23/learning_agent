"""User-selected covers, recoverable notes and original audio independent of timetables."""
import sqlalchemy as sa

from .db import Base


course_styles = sa.Table(
    "course_styles", Base.metadata,
    sa.Column("course_id", sa.ForeignKey("courses.id", ondelete="CASCADE"), primary_key=True),
    sa.Column("category", sa.String(40), nullable=False),
    sa.Column("cover", sa.String(32), nullable=False),
)

archived_audio = sa.Table(
    "archived_audio", Base.metadata,
    sa.Column("recording_id", sa.ForeignKey("recordings.id", ondelete="CASCADE"), primary_key=True),
    sa.Column("course", sa.String(120), nullable=False),
    sa.Column("starts", sa.BigInteger, nullable=False),
)

time_marks = sa.Table(
    "recording_time_marks", Base.metadata,
    sa.Column("recording_id", sa.ForeignKey("recordings.id", ondelete="CASCADE"), primary_key=True),
    sa.Column("offset_ms", sa.Integer, primary_key=True),
)

note_trash = sa.Table(
    "note_trash", Base.metadata,
    sa.Column("id", sa.String(36), primary_key=True),
    sa.Column("owner", sa.ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False),
    sa.Column("origin", sa.String, nullable=False),
    sa.Column("document", sa.String, nullable=False),
    sa.Column("source", sa.JSON, nullable=False),
    sa.Column("history", sa.JSON, nullable=False),
    sa.Column("title", sa.String(200), nullable=False),
    sa.Column("deleted_at", sa.BigInteger, nullable=False),
)

tables = (course_styles, archived_audio, time_marks, note_trash)


# One inverse per original page. The version guards against edits from another device.
annotation_undo = sa.Table(
    "annotation_undo", Base.metadata,
    sa.Column("asset_id", sa.ForeignKey("assets.id", ondelete="CASCADE"), primary_key=True),
    sa.Column("page", sa.Integer, primary_key=True),
    sa.Column("owner", sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    sa.Column("origin", sa.String, nullable=False),
    sa.Column("version", sa.String(64), nullable=False),
    sa.Column("previous", sa.Text, nullable=False),
)
