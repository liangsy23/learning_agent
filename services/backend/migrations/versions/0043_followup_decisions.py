"""Retain per-user follow-up decisions and optional practice answers."""
from alembic import op
from learning.continuations import decisions
revision = "0043"
down_revision = "0042"


def upgrade():
    decisions.create(op.get_bind())


def downgrade():
    decisions.drop(op.get_bind())
