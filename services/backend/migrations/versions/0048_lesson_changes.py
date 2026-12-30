"""Receipts, revision-guarded undo and lesson-linked reminders."""
from alembic import op
revision = "0048"
down_revision = "0047"


def upgrade():
    from learning.classroom_changes import changes
    changes.create(op.get_bind(), checkfirst=True)


def downgrade():
    op.drop_table("lesson_changes")
