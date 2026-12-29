"""Canonical conversations, native bindings and durable execution records."""

import sqlalchemy as sa

from .db import Base


conversations = sa.Table(
    "agent_conversations", Base.metadata,
    sa.Column("id", sa.String(36), primary_key=True),
    sa.Column("owner", sa.ForeignKey("users.id"), nullable=False, index=True),
    sa.Column("title", sa.String(200), nullable=False),
    sa.Column("created", sa.BigInteger, nullable=False),
    sa.Column("updated", sa.BigInteger, nullable=False),
    sa.Column("archived", sa.Boolean, nullable=False),
)
native_sessions = sa.Table(
    "agent_native_sessions", Base.metadata,
    sa.Column("id", sa.String(36), primary_key=True),
    sa.Column("conversation_id", sa.ForeignKey("agent_conversations.id"), nullable=False),
    sa.Column("engine", sa.String(16), nullable=False),
    sa.Column("origin", sa.String, nullable=False),
    sa.Column("course_scope", sa.String(36), nullable=False, server_default=""),
    sa.Column("session_id", sa.String(240)),
    sa.Column("chat_id", sa.String(240)),
    sa.Column("user_id", sa.String(240), nullable=False),
    sa.Column("agent_id", sa.String(240), nullable=False),
    sa.Column("synced_order", sa.BigInteger, nullable=False),
    sa.UniqueConstraint("conversation_id", "engine", "origin", "course_scope", name="uq_native_session_scope"),
    sa.UniqueConstraint("engine", "origin", "agent_id", "user_id", "session_id", name="uq_agent_native_identity"),
)
runs = sa.Table(
    "agent_runs", Base.metadata,
    sa.Column("id", sa.String(36), primary_key=True),
    sa.Column("owner", sa.ForeignKey("users.id"), nullable=False, index=True),
    sa.Column("conversation_id", sa.ForeignKey("agent_conversations.id"), nullable=False, index=True),
    sa.Column("engine", sa.String(16), nullable=False),
    sa.Column("capability", sa.String(48), nullable=False),
    sa.Column("text", sa.Text, nullable=False),
    sa.Column("payload", sa.JSON, nullable=False),
    sa.Column("fingerprint", sa.String(64), nullable=False),
    sa.Column("state", sa.String(24), nullable=False),
    sa.Column("created", sa.BigInteger, nullable=False),
    sa.Column("updated", sa.BigInteger, nullable=False),
    sa.Column("native_ref", sa.ForeignKey("agent_native_sessions.id")),
    sa.Column("native_turn", sa.String(240)),
    sa.Column("native_seq", sa.BigInteger, nullable=False),
    sa.Column("dispatched", sa.Boolean, nullable=False),
    sa.Column("attempts", sa.Integer, nullable=False),
    sa.Column("answer", sa.Text, nullable=False),
    sa.Column("waiting", sa.JSON),
    sa.Column("error", sa.String(400), nullable=False),
    sa.Column("cancel_requested", sa.Boolean, nullable=False),
    sa.Column("lease", sa.String(36)),
    sa.Column("lease_until", sa.BigInteger, nullable=False),
)


def readable_payload():
    """Postgres accepts escaped NUL in JSON but cannot extract *any* of its keys.

    Older reader excerpts could carry this character. Sanitize only the SQL
    projection so unrelated grants can still be checked without rewriting data.
    """
    return sa.cast(sa.func.replace(sa.cast(runs.c.payload, sa.Text), r"\u0000", r"\ufffd"), sa.JSON)


def course_scope(payload):
    """Resolve the same scope for admission, engine handoff and history tools."""
    return ((payload.get("source") or {}).get("course_id") or
            (payload.get("source_info") or {}).get("course_id") or
            (payload.get("guide_request") or {}).get("course_id") or payload.get("course_hint") or "")


def in_course(scope):
    # Historical runs predate scoped sessions. Resolve these using their
    # explicit source, never a guessed association from another turn.
    previous = readable_payload()
    return sa.func.coalesce(previous["source"]["course_id"].as_string(),
        previous["source_info"]["course_id"].as_string(),
        previous["guide_request"]["course_id"].as_string(),
        previous["course_hint"].as_string()) == str(scope)


ACTIVE_STATES = ("queued", "running", "recovering", "waiting_input", "cancelling")
TERMINAL_STATES = ("completed", "failed", "cancelled", "interrupted")
sa.Index("uq_agent_active_conversation", runs.c.conversation_id, runs.c.engine, unique=True,
         postgresql_where=runs.c.state.in_(ACTIVE_STATES))
sa.Index("ix_agent_runs_claim", runs.c.state, runs.c.lease_until)
messages = sa.Table(
    "agent_messages", Base.metadata,
    sa.Column("id", sa.String(36), primary_key=True),
    sa.Column("conversation_id", sa.ForeignKey("agent_conversations.id"), nullable=False, index=True),
    sa.Column("run_id", sa.ForeignKey("agent_runs.id")),
    sa.Column("role", sa.String(16), nullable=False),
    sa.Column("text", sa.Text, nullable=False),
    sa.Column("data", sa.JSON, nullable=False),
    sa.Column("created", sa.BigInteger, nullable=False),
    sa.Column("ordinal", sa.BigInteger, sa.Identity(), nullable=False, unique=True),
    sa.Column("native_ref", sa.ForeignKey("agent_native_sessions.id")),
    sa.Column("native_message", sa.String(240)),
    sa.UniqueConstraint("native_ref", "native_message"),
)
events = sa.Table(
    "agent_events", Base.metadata,
    sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
    sa.Column("run_id", sa.ForeignKey("agent_runs.id"), nullable=False, index=True),
    sa.Column("kind", sa.String(32), nullable=False),
    sa.Column("data", sa.JSON, nullable=False),
    sa.Column("created", sa.BigInteger, nullable=False),
    sa.Column("native_seq", sa.BigInteger),
    sa.UniqueConstraint("run_id", "native_seq"),
)
commands = sa.Table(
    "agent_commands", Base.metadata,
    sa.Column("id", sa.String(36), primary_key=True),
    sa.Column("run_id", sa.ForeignKey("agent_runs.id"), nullable=False, index=True),
    sa.Column("kind", sa.String(16), nullable=False),
    sa.Column("data", sa.JSON, nullable=False),
    sa.Column("state", sa.String(16), nullable=False),
    sa.Column("created", sa.BigInteger, nullable=False),
)
tables = (conversations, native_sessions, runs, messages, events, commands)

# 0010 imports the tuple above. Keep later migrations out of its table list.
workspace_snapshots = sa.Table(
    "workspace_snapshots", Base.metadata,
    sa.Column("id", sa.String(36), primary_key=True),
    sa.Column("owner", sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    sa.Column("asset_id", sa.ForeignKey("assets.id", ondelete="CASCADE"), nullable=False, index=True),
    sa.Column("manifest", sa.JSON, nullable=False),
    sa.Column("created", sa.BigInteger, nullable=False),
)

# The conversation remains the canonical transcript. Method cards retain
# pointers to the first and latest statements, or an immutable saved trial.
method_cards = sa.Table(
    "workspace_method_cards", Base.metadata,
    sa.Column("owner", sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    sa.Column("id", sa.String(36), primary_key=True),
    sa.Column("conversation_id", sa.ForeignKey("agent_conversations.id", ondelete="CASCADE"), nullable=False),
    sa.Column("method", sa.String(16), nullable=False),
    sa.Column("state", sa.JSON, nullable=False),
    sa.Column("first_run", sa.ForeignKey("agent_runs.id", ondelete="CASCADE")),
    sa.Column("latest_run", sa.ForeignKey("agent_runs.id", ondelete="CASCADE")),
    sa.Column("status", sa.String(16), nullable=False),
    sa.Column("resume_at", sa.BigInteger),
    sa.Column("revision", sa.Integer, nullable=False),
    sa.Column("updated", sa.BigInteger, nullable=False),
    sa.Index("ix_workspace_methods_owner_updated", "owner", "updated"),
)
