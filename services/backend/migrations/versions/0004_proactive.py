import sqlalchemy as sa
from alembic import op
from learning.advice_schema import deliveries, jobs, outbox, preferences

revision = "0004"
down_revision = "0003"


def upgrade():
    op.add_column(
        "lessons", sa.Column("revision", sa.Integer, nullable=False, server_default="1")
    )
    for table in (preferences, jobs, outbox, deliveries):
        table.create(op.get_bind())


def downgrade():
    for table in (deliveries, outbox, jobs, preferences):
        table.drop(op.get_bind())
    op.drop_column("lessons", "revision")
