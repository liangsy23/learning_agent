"""Course-linked native answers and the private practice sessions they lead to."""
import sqlalchemy as sa

from .db import Base


attempts = sa.Table(
    "mastery_attempts", Base.metadata,
    sa.Column("run_id", sa.ForeignKey("agent_runs.id", ondelete="CASCADE"), primary_key=True),
    sa.Column("owner", sa.ForeignKey("users.id"), nullable=False, index=True),
    sa.Column("course_id", sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False),
    sa.Column("source", sa.JSON, nullable=False),
    sa.Column("question_id", sa.Text, nullable=False),
    sa.Column("topic", sa.Text, nullable=False),
    sa.Column("prompt", sa.Text, nullable=False),
    sa.Column("learner_answer", sa.Text, nullable=False),
    sa.Column("feedback", sa.Text, nullable=False),
    sa.Column("correct", sa.Boolean, nullable=True),  # NULL means a final native partial grade.
    sa.Column("independent", sa.Boolean, nullable=False),
    sa.Column("graded_at", sa.BigInteger, nullable=False),
)

recommendations = sa.Table(
    "mastery_recommendations", Base.metadata,
    sa.Column("id", sa.String(36), primary_key=True),
    sa.Column("owner", sa.ForeignKey("users.id"), nullable=False),
    sa.Column("evidence_id", sa.ForeignKey("mastery_attempts.run_id", ondelete="CASCADE"), nullable=False),
    sa.Column("state", sa.String(16), nullable=False),
    sa.Column("available_at", sa.BigInteger, nullable=False),
    sa.Column("correct_streak", sa.Integer, nullable=False, default=0),
    sa.Column("practice_id", sa.ForeignKey("agent_conversations.id")),
    sa.Column("reviewed_id", sa.ForeignKey("agent_conversations.id")),
    sa.Column("goal_id", sa.String(36)),
)
sa.Index("ix_mastery_recommendations_due", recommendations.c.owner,
         recommendations.c.state, recommendations.c.available_at)

practices = sa.Table(
    "mastery_practices", Base.metadata,
    sa.Column("conversation_id", sa.ForeignKey("agent_conversations.id", ondelete="CASCADE"), primary_key=True),
    sa.Column("recommendation_id", sa.ForeignKey("mastery_recommendations.id", ondelete="CASCADE"), nullable=False),
)
