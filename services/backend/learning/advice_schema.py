"""Storage for Phase 4. Decision jobs and delivery are committed together."""

import sqlalchemy as sa

from .classroom_schema import field, lessons, ref, table
from .db import Base

preferences = sa.Table(
    "advice_preferences",
    Base.metadata,
    sa.Column("owner", sa.ForeignKey("users.id"), primary_key=True),
    field("settings", sa.JSON),
)
jobs = table(
    "advice_jobs",
    ref("lesson_id", "lessons"),
    field("revision", sa.Integer),
    field("kind", sa.String(10)),
    field("state", sa.String(16)),
    field("due", sa.BigInteger),
    field("expires", sa.BigInteger),
    field("attempts", sa.Integer),
    field("reason", sa.Text),
    field("fingerprint", sa.String(64)),
    sa.Column("lease", sa.String(36)),
    sa.UniqueConstraint("lesson_id", "revision", "kind"),
)
outbox = table(
    "advice_outbox",
    ref("job_id", "advice_jobs"),
    ref("source_lesson", "lessons"),
    field("source_revision", sa.Integer),
    field("course", sa.String(120)),
    field("body", sa.Text),
    field("citation", sa.JSON),
    field("channel", sa.String(10)),
    field("state", sa.String(16)),
    field("available", sa.BigInteger),
    sa.Column("published", sa.BigInteger),
    field("edition", sa.Integer),
    sa.Column("acknowledged", sa.BigInteger),
    sa.UniqueConstraint("job_id"),
)
sa.Index("ix_advice_jobs_due", jobs.c.state, jobs.c.due)

# Revision 0002 uses the original Table object when upgrading a new database.
schedule = sa.table(
    "lessons",
    *(sa.column(c.name, c.type) for c in lessons.c),
    sa.column("revision", sa.Integer),
    sa.column("teacher", sa.String(120)),
    sa.column("location", sa.String(120)),
    sa.column("teaching_week", sa.Integer),
    sa.column("week_pattern", sa.String(8)),
)

deliveries = table(
    "advice_deliveries",
    ref("message_id", "advice_outbox"),
    field("edition", sa.Integer),
    field("published", sa.BigInteger),
    sa.Column("android_ack", sa.BigInteger),
    sa.UniqueConstraint("message_id", "edition"),
)
