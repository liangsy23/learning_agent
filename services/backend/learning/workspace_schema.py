"""Backend references to DeepTutor content and student learning evidence."""

import sqlalchemy as sa

from .classroom_schema import field, ref, table

notes = table(
    "workspace_notes",
    field("origin", sa.String),
    field("document", sa.String),
    field("source", sa.JSON),
)
materials = table(
    "workspace_materials",
    ref("asset_id", "assets"),
    field("origin", sa.String),
    field("upstream", sa.String),
    field("pages", sa.Integer),
    field("unit", sa.String),
    sa.UniqueConstraint("asset_id", "origin"),
)
activities = table(
    "study_activities",
    field("kind", sa.String(16)),
    field("source", sa.JSON),
    field("product", sa.JSON),
    field("created", sa.BigInteger),
    sa.Column("answer", sa.JSON),
    sa.Column("draft", sa.JSON(none_as_null=True)),
    sa.Column("answered_at", sa.BigInteger),
    # The learner touched this activity. Creation, reads and refreshes don't count.
    sa.Column("touched_at", sa.BigInteger),
    sa.Column("reflection", sa.JSON(none_as_null=True)),
    sa.Column("origin_run", sa.String(36)),
    sa.Column("variant_of", sa.String(36)),
    ref("recording_id", "recordings", True),
    sa.Index("ix_study_owner_answered", "owner", "answered_at"),
    sa.Index("ix_study_owner_touch", "owner", "touched_at", "id",
             postgresql_where=sa.text("touched_at IS NOT NULL")),
)

guides = sa.Table(
    "study_guides", activities.metadata,
    sa.Column("root", sa.ForeignKey("agent_runs.id", ondelete="CASCADE"), primary_key=True),
    sa.Column("owner", sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    sa.Column("course_id", sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False),
    sa.Column("current_run", sa.ForeignKey("agent_runs.id", ondelete="CASCADE"), nullable=False),
    sa.Column("activity_id", sa.ForeignKey("study_activities.id", ondelete="CASCADE"), nullable=False),
    field("step", sa.Integer),
    field("updated", sa.BigInteger),
    field("expires", sa.BigInteger),
    field("closed", sa.Boolean),
    sa.Index("ix_study_guides_owner_updated", "owner", "updated", postgresql_where=sa.text("NOT closed")),
)

appearances = sa.Table(
    "study_appearances", activities.metadata,
    sa.Column("owner", sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    sa.Column("key", sa.String(36), primary_key=True),
    field("seen", sa.Integer),
    sa.Column("previous_seen", sa.BigInteger),
    field("last_seen", sa.BigInteger),
    field("decision", sa.String(16)),
    field("until", sa.BigInteger),
    field("expires", sa.BigInteger),
    sa.Index("ix_appearance_owner_seen", "owner", "last_seen"),
)

# Deliberately separate from agent_events, message history and native chat sessions.
study_generations = sa.Table(
    "study_generations", activities.metadata,
    sa.Column("run_id", sa.ForeignKey("agent_runs.id", ondelete="CASCADE"), primary_key=True),
    sa.Column("origin", sa.String, nullable=False),
    sa.Column("native_session", sa.String),
    sa.Column("staged", sa.JSON(none_as_null=True)),
    sa.UniqueConstraint("origin", "native_session", name="uq_study_generation_session"),
)
