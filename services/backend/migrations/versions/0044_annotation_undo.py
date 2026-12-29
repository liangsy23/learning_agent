"""Keep the previous annotation for a guarded, page-specific undo."""
from alembic import op
from learning.study_storage import annotation_undo

revision = "0044"
down_revision = "0043"


def upgrade():
    annotation_undo.create(op.get_bind())


def downgrade():
    annotation_undo.drop(op.get_bind())
