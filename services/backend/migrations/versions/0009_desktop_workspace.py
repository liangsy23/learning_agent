from alembic import op
from learning.desktop_schema import tables

revision = "0009"
down_revision = "0008"


def upgrade():
    for table in tables:
        table.create(op.get_bind())


def downgrade():
    for table in reversed(tables):
        table.drop(op.get_bind())
