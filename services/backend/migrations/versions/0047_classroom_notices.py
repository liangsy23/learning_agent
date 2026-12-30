"""Autonomous date notices. Keep original transcript and decisions independent."""
from alembic import op
revision = "0047"
down_revision = "0046"


def upgrade():
    from learning.classroom_notices import digests
    digests.create(op.get_bind(), checkfirst=True)


def downgrade():
    # Derived entries can be rebuilt from the recordings when available.
    op.drop_table("classroom_notices")
