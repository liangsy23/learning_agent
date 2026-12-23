"""Immutable storage definition for migration 0034. All times are Unix milliseconds."""

import sqlalchemy as sa

from .db import Base


def ref(target):
    return sa.ForeignKey(target + ".id", ondelete="CASCADE")


opportunities = sa.Table(
    "opportunities",
    Base.metadata,
    sa.Column("id", sa.String(36), primary_key=True),
    sa.Column("owner", ref("users"), nullable=False),
    sa.Column("run_id", ref("agent_runs"), nullable=False),
    sa.Column("conversation_id", ref("agent_conversations"), nullable=False),
    sa.Column("message_id", ref("agent_messages"), nullable=False, unique=True),
    sa.Column("reason", sa.String(10), nullable=False),
    sa.Column("state", sa.String(12), nullable=False),
    sa.Column("revision", sa.Integer, nullable=False),
    sa.Column("created", sa.BigInteger, nullable=False),
    sa.Column("expires", sa.BigInteger, nullable=False),
    sa.Column("lease", sa.String(36)),
    sa.Column("lease_until", sa.BigInteger),
    sa.Column("offered_at", sa.BigInteger),
    sa.Column("kept", sa.Boolean, nullable=False),
    sa.Column("template", sa.String(24)),
    sa.Column("version", sa.Integer, nullable=False),
    sa.Column("context_key", sa.String(64)),
    sa.Column("course_id", ref("courses")),
    sa.Column("plan", sa.JSON, nullable=False),
    sa.Column("progress", sa.JSON, nullable=False),
    sa.Index("ix_opportunity_user", "owner", "offered_at"),
    sa.Index("ix_opportunity_queue", "state", "lease_until", "created"),
)
attempts = sa.Table(
    "experiment_attempts",
    Base.metadata,
    sa.Column("id", sa.String(36), primary_key=True),
    sa.Column("owner", ref("users"), nullable=False),
    sa.Column("opportunity_id", ref("opportunities"), nullable=False),
    sa.Column("request_id", sa.String(36), nullable=False),
    sa.Column("revision", sa.Integer, nullable=False),
    sa.Column("kind", sa.String(16), nullable=False),
    sa.Column("at_ms", sa.BigInteger, nullable=False),
    sa.Column("entry", sa.JSON, nullable=False),
    sa.Column("receipt", sa.JSON, nullable=False),
    sa.UniqueConstraint("owner", "opportunity_id", "request_id"),
    sa.UniqueConstraint("opportunity_id", "revision"),
)
tables = opportunities, attempts
