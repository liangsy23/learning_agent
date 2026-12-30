"""Keep an append-only receipt so that undo never replaces a student's whole notebook."""
import sqlalchemy as sa
from alembic import op

revision = "0046"
down_revision = "0045"


def upgrade():
    from learning.note_additions import entries
    entries.create(op.get_bind(), checkfirst=True)


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM note_additions)")):
        raise RuntimeError("Keep addition receipts. Roll back the app or restore the verified backup.")
    op.drop_table("note_additions")
