"""Personal checkpoints and corrections for the learning workspace."""
from alembic import op
import sqlalchemy as sa

revision = "0031_c_study_journal"
down_revision = "0030"


def upgrade():
    op.create_table(
        "study_checkpoints",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner", sa.String(36), sa.ForeignKey("users.id"), nullable=False, index=True),
        sa.Column("asset", sa.String(36), sa.ForeignKey("assets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("updated", sa.BigInteger(), nullable=False),
        sa.Column("state", sa.JSON(), nullable=False),
    )
    op.create_table(
        "study_corrections",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner", sa.String(36), sa.ForeignKey("users.id"), nullable=False, index=True),
        sa.Column("asset", sa.String(36), sa.ForeignKey("assets.id", ondelete="CASCADE")),
        sa.Column("recording", sa.String(36), sa.ForeignKey("recordings.id", ondelete="CASCADE")),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("original", sa.Text(), nullable=False),
        sa.Column("revision", sa.Text(), nullable=False),
        sa.Column("created", sa.BigInteger(), nullable=False),
    )


def downgrade():
    op.drop_table("study_corrections")
    op.drop_table("study_checkpoints")
