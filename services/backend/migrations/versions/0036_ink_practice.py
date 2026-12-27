"""Keep an owner-scoped, retry-safe exercise for each confirmed handwriting review."""
from alembic import op
import sqlalchemy as sa

revision = "0036"
down_revision = "0035"


def upgrade():
    op.create_table(
        "ink_practice",
        sa.Column("owner", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("asset", sa.String(36), sa.ForeignKey("assets.id", ondelete="CASCADE")),
        sa.Column("page", sa.Integer()),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("kinds", sa.JSON(), nullable=False),
        sa.Column("current_kind", sa.String(32), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("passed", sa.Integer(), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_attempt", sa.JSON()),
    )
    op.create_index("ix_ink_practice_owner_due", "ink_practice", ["owner", "due_at", "id"])


def downgrade():
    op.drop_table("ink_practice")
