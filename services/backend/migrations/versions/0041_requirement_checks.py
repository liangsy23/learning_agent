"""Keep the sources and result of each explicit assignment comparison."""
from alembic import op
from learning.workbook import checks

revision = "0041"
down_revision = "0040"


def upgrade():
    checks.create(op.get_bind())


def downgrade():
    checks.drop(op.get_bind())
