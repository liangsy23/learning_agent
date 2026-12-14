"""Search image-only lecture pages as a low-priority, resumable job."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY

revision = "0029"
down_revision = "0028"


def upgrade():
    op.add_column("library_pages", sa.Column("ocr", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.create_table("library_scans",
        sa.Column("asset_id", sa.String(36), sa.ForeignKey("library_documents.asset_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("pending", ARRAY(sa.Integer())),
        sa.Column("recognized", sa.Integer(), nullable=False),
        sa.Column("skipped", sa.Integer(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("lease", sa.String(36)),
        sa.Column("after", sa.BigInteger(), nullable=False),
        sa.Column("updated", sa.BigInteger(), nullable=False))
    op.create_index("ix_library_scans", "library_scans", ["after", "updated"],
                    postgresql_where=sa.text("pending IS NULL OR cardinality(pending) > 0"))
    # No extraction under the migration lock. NULL requests a single inventory.
    op.execute("""INSERT INTO library_scans (asset_id, recognized, skipped, attempts, after, updated)
        SELECT d.asset_id, 0, 0, 0, 0, 0 FROM library_documents d JOIN assets a ON a.id=d.asset_id
        WHERE d.state IN ('empty','partial','ready') AND NOT a.internal_snapshot
        AND lower(a.name) LIKE '%.pdf'""")


def downgrade():
    op.drop_table("library_scans")
    op.drop_column("library_pages", "ocr")
