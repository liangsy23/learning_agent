from alembic import op
from learning.agent_import_schema import grants

revision = "0012"
down_revision = "0011"


def upgrade():
    grants.create(op.get_bind())


def downgrade():
    grants.drop(op.get_bind())
