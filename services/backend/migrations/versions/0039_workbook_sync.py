"""Editable, account-scoped notebooks and idempotent writes."""
from alembic import op
from learning.workbook_sync import books, writes

revision = "0039"
down_revision = "0038"


def upgrade():
    books.create(op.get_bind())
    writes.create(op.get_bind())


def downgrade():
    writes.drop(op.get_bind())
    books.drop(op.get_bind())
