from alembic import op
from learning.workspace_schema import activities, materials, notes

revision = "0005"
down_revision = "0004"


def upgrade():
    for table in (notes, materials, activities):
        table.create(op.get_bind())


def downgrade():
    for table in (activities, materials, notes):
        table.drop(op.get_bind())
