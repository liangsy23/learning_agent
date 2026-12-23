"""Message-bound practice invitations and immutable command receipts."""

from alembic import op

from learning import agent_schema, classroom_schema  # noqa:F401
from learning.experiment_schema import tables

revision = "0034"
down_revision = "0033"


def upgrade():
    for table in tables:
        table.create(op.get_bind())


def downgrade():
    for table in reversed(tables):
        table.drop(op.get_bind())
