"""Scoped native grade information, teaching decisions and non-leaking diagnostic probes."""
from alembic import op

from learning import classroom_schema, agent_schema  # noqa: F401
from learning.teaching_schema import tables

revision = "0033"
down_revision = "0032"


def upgrade():
    for table in tables:
        table.create(op.get_bind())


def downgrade():
    for table in reversed(tables):
        table.drop(op.get_bind())
