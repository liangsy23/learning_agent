from alembic import op
from learning.exam_schema import exams

revision = "0017"
down_revision = "0016"


def upgrade():
    exams.create(op.get_bind())


def downgrade():
    exams.drop(op.get_bind())
