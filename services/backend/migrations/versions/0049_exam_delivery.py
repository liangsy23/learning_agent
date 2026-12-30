"""Independent timed attempts and their separate, untimed follow-up exercises."""
from alembic import op

revision = "0049"
down_revision = "0048"


def upgrade():
    # New installations construct the current table in 0017.
    op.execute("ALTER TABLE study_exams ADD COLUMN IF NOT EXISTS delivery JSON")


def downgrade():
    op.execute("ALTER TABLE study_exams DROP COLUMN IF EXISTS delivery")
