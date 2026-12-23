"""Student corrections, pins and server-graded skill checks. No grade backfill."""
from alembic import op

from learning import classroom_schema, agent_schema  # noqa: F401
from learning.evidence_schema import tables

revision = "0032"
down_revision = "0031"


def upgrade():
    for table in tables:
        table.create(op.get_bind())


def downgrade():
    for table in reversed(tables):
        table.drop(op.get_bind())
