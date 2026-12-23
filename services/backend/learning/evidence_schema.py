"""Immutable schema snapshot for 0032. Original answers remain in their native tables."""
import sqlalchemy as sa

from .db import Base


def owner():
    return sa.Column("owner", sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)


changes = sa.Table(
    "attempt_evidence_changes", Base.metadata,
    owner(),
    sa.Column("evidence_id", sa.String(120), nullable=False),
    sa.Column("revision", sa.Integer, nullable=False),
    sa.Column("at_ms", sa.BigInteger, nullable=False),
    sa.Column("pinned", sa.Boolean, nullable=False),
    sa.Column("correction", sa.JSON, nullable=False),
    sa.PrimaryKeyConstraint("owner", "evidence_id"),
)

checks = sa.Table(
    "verified_skill_checks", Base.metadata,
    sa.Column("id", sa.String(36), primary_key=True),
    owner(),
    sa.Column("course_id", sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False),
    sa.Column("run_id", sa.ForeignKey("agent_runs.id", ondelete="CASCADE")),
    sa.Column("kind", sa.String(16), nullable=False),
    sa.Column("instance", sa.String(36), nullable=False),
    sa.Column("skill_id", sa.String(80), nullable=False),
    sa.Column("source", sa.JSON, nullable=False),
    sa.Column("record", sa.JSON, nullable=False),
    sa.Column("at_ms", sa.BigInteger, nullable=False),
    sa.UniqueConstraint("owner", "kind", "instance", "skill_id"),
    sa.Index("ix_verified_skill_checks_owner", "owner", "skill_id", "at_ms"),
)

tables = changes, checks
