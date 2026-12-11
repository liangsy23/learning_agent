from alembic import op
from learning.report_shares import shares

revision = "0019"
down_revision = "0018"


def upgrade():
    shares.create(op.get_bind())


def downgrade():
    shares.drop(op.get_bind())
