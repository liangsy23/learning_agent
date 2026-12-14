"""Keep the text of owned, immutable files across application restarts."""
from alembic import op
import sqlalchemy as sa

revision = "0025"
down_revision = "0024"


def upgrade():
    op.create_table(
        "library_documents",
        sa.Column("asset_id", sa.String(36), sa.ForeignKey("assets.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("attempts", sa.Integer, nullable=False),
        sa.Column("lease", sa.String(36)),
        sa.Column("after", sa.BigInteger, nullable=False),
        sa.Column("preview", sa.LargeBinary),
    )
    op.create_index("ix_library_claim", "library_documents", ["state", "after"])
    op.create_table(
        "library_pages",
        sa.Column("asset_id", sa.String(36), sa.ForeignKey("library_documents.asset_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("page", sa.Integer, primary_key=True),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column("folded", sa.Text, nullable=False),
    )


def downgrade():
    op.drop_table("library_pages")
    op.drop_table("library_documents")
