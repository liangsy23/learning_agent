from alembic import op
from learning.classroom_schema import personal_evidence

revision = "0003"
down_revision = "0002"


def upgrade():
    personal_evidence.create(op.get_bind())


def downgrade():
    personal_evidence.drop(op.get_bind())
