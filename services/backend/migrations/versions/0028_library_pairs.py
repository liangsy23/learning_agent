"""Bound Chinese page lookup without requiring a database extension."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY

revision = "0028"
down_revision = "0027"


def upgrade():
    # Older pages remain readable while the indexer fills in small batches.
    op.add_column("library_pages", sa.Column("pairs", ARRAY(sa.Text()), nullable=True))
    # Keep the pending list small enough for interactive search while a
    # large volume of scans is being added. Unit is KiB, scoped to this index.
    op.create_index("ix_library_pairs", "library_pages", ["pairs"], postgresql_using="gin",
                    postgresql_with={"gin_pending_list_limit": 128})
    op.create_index("ix_library_unpaired", "library_pages", ["asset_id", "page"],
                    postgresql_where=sa.text("pairs IS NULL"))
    # One retry for timed out legacy presentations, including mislabeled ones.
    op.execute("""UPDATE library_documents SET state='queued', attempts=0, after=0, lease=NULL
        WHERE state='failed' AND asset_id IN (
          SELECT id FROM assets WHERE NOT internal_snapshot AND lower(name) ~ '[.]pptx?$')""")


def downgrade():
    op.execute("UPDATE library_documents SET state='queued', attempts=0, after=0, lease=NULL WHERE state='rendering'")
    op.drop_index("ix_library_unpaired", table_name="library_pages")
    op.drop_index("ix_library_pairs", table_name="library_pages")
    op.drop_column("library_pages", "pairs")
