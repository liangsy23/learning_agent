"""Automatically retry a requested lookup while its source pages are being indexed."""
from alembic import op
import sqlalchemy as sa

revision = "0030"
down_revision = "0029"


def upgrade():
    op.create_table("study_page_waits",
        sa.Column("run_id", sa.String(36), sa.ForeignKey("agent_runs.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("course_id", sa.String(36), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("after", sa.BigInteger(), nullable=False))
    op.create_index("ix_page_wait_due", "study_page_waits", ["after"])


def downgrade():
    op.drop_table("study_page_waits")
