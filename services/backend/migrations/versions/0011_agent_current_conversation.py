from alembic import op
from learning.agent_ui_schema import preferences

revision = "0011"
down_revision = "0010"


def upgrade():
    preferences.create(op.get_bind())


def downgrade():
    preferences.drop(op.get_bind())
