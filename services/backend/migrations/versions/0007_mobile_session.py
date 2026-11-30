import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade():
    op.add_column(
        "sessions",
        sa.Column("persistent", sa.Boolean, nullable=False, server_default=sa.false()),
    )


def downgrade():
    op.drop_column("sessions", "persistent")
