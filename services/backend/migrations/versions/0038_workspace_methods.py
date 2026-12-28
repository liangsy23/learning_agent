"""Durable trial values and references for continuing a teaching dialogue."""
from alembic import op
from learning.agent_schema import method_cards

revision = "0038"
down_revision = "0037"


def upgrade():
    method_cards.create(op.get_bind())


def downgrade():
    method_cards.drop(op.get_bind())
