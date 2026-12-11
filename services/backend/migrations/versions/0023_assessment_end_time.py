"""Allow students to declare when their independent assessment ends."""
from alembic import op
import sqlalchemy as sa

revision = "0023"
down_revision = "0022"


def upgrade():
    op.add_column("active_assessment_rules", sa.Column("ends_at", sa.BigInteger))


def downgrade():
    op.drop_column("active_assessment_rules", "ends_at")
