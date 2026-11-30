from alembic import op
from learning.classroom_schema import tables

revision = "0002"
down_revision = "0001"


def upgrade():
    for table in tables:
        table.create(op.get_bind())


def downgrade():
    for table in reversed(tables):
        table.drop(op.get_bind())
