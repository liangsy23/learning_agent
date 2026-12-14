"""Recover independent practice without putting answers in the conversation log."""
from alembic import op
import sqlalchemy as sa

revision = "0024"
down_revision = "0023"


def upgrade():
    op.add_column("study_activities", sa.Column("draft", sa.JSON(none_as_null=True)))
    op.add_column("study_activities", sa.Column("answered_at", sa.BigInteger))
    op.create_index("ix_study_owner_answered", "study_activities", ["owner", "answered_at"])
    op.create_table(
        "study_generations",
        sa.Column("run_id", sa.String(36), sa.ForeignKey("agent_runs.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("origin", sa.String, nullable=False),
        sa.Column("native_session", sa.String),
        sa.Column("staged", sa.JSON(none_as_null=True)),
        sa.UniqueConstraint("origin", "native_session", name="uq_study_generation_session"),
    )


def downgrade():
    op.drop_table("study_generations")
    op.drop_index("ix_study_owner_answered", table_name="study_activities")
    op.drop_column("study_activities", "answered_at")
    op.drop_column("study_activities", "draft")
