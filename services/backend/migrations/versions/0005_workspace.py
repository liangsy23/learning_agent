from alembic import op
import sqlalchemy as sa
from learning.workspace_schema import materials, notes

revision = "0005"
down_revision = "0004"


def upgrade():
    for table in (notes, materials):
        table.create(op.get_bind())
    # Freeze revision 0005. Importing the live activities table here would
    # create 0024's columns twice on a clean database.
    op.create_table(
        "study_activities",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("source", sa.JSON, nullable=False),
        sa.Column("product", sa.JSON, nullable=False),
        sa.Column("created", sa.BigInteger, nullable=False),
        sa.Column("answer", sa.JSON),
        sa.Column("recording_id", sa.String(36), sa.ForeignKey("recordings.id")),
    )
    op.create_index("ix_study_activities_owner", "study_activities", ["owner"])


def downgrade():
    op.drop_table("study_activities")
    for table in (materials, notes):
        table.drop(op.get_bind())
