"""Read-only grants for a chosen immutable revision of a study report."""
from alembic import op
from learning.report_shares import revision_shares

revision = "0021"
down_revision = "0020"


def upgrade():
    revision_shares.create(op.get_bind())


def downgrade():
    revision_shares.drop(op.get_bind())
