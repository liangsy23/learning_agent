"""Unified conversations with resumable native execution references."""
from alembic import op
from learning.agent_schema import tables

revision = "0010"
down_revision = "0009"


def upgrade():
    for table in tables:
        table.create(op.get_bind())


def downgrade():
    for table in reversed(tables):
        table.drop(op.get_bind())
