"""Keep a student's original page tap separate from editable and derived evidence."""
from alembic import op

from learning import classroom_schema  # noqa: F401 - register the original lesson and audio FKs
from learning.lesson_schema import tables

revision = "0031"
down_revision = "0030"


def upgrade():
    for table in tables:
        table.create(op.get_bind())


def downgrade():
    for table in reversed(tables):
        table.drop(op.get_bind())
