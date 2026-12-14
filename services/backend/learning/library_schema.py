"""An asset is immutable. Ownership and course always come from its current row."""
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY

from .db import Base

documents = sa.Table(
    "library_documents", Base.metadata,
    sa.Column("asset_id", sa.String(36), sa.ForeignKey("assets.id", ondelete="CASCADE"), primary_key=True),
    sa.Column("revision", sa.Integer, nullable=False),
    sa.Column("state", sa.String(16), nullable=False),
    sa.Column("attempts", sa.Integer, nullable=False),
    sa.Column("lease", sa.String(36)),
    sa.Column("after", sa.BigInteger, nullable=False),
    sa.Column("preview", sa.LargeBinary),
    sa.Index("ix_library_claim", "state", "after"),
)

pages = sa.Table(
    "library_pages", Base.metadata,
    sa.Column("asset_id", sa.String(36), sa.ForeignKey("library_documents.asset_id", ondelete="CASCADE"), primary_key=True),
    sa.Column("page", sa.Integer, primary_key=True),
    sa.Column("body", sa.Text, nullable=False),
    sa.Column("folded", sa.Text, nullable=False),
    sa.Column("pairs", ARRAY(sa.Text())),
    sa.Column("ocr", sa.Boolean, nullable=False, server_default=sa.false()),
    sa.Index("ix_library_pairs", "pairs", postgresql_using="gin",
             postgresql_with={"gin_pending_list_limit": 128}),
    sa.Index("ix_library_unpaired", "asset_id", "page", postgresql_where=sa.text("pairs IS NULL")),
)

scans = sa.Table(
    "library_scans", Base.metadata,
    sa.Column("asset_id", sa.String(36), sa.ForeignKey("library_documents.asset_id", ondelete="CASCADE"), primary_key=True),
    sa.Column("pending", ARRAY(sa.Integer())),
    sa.Column("recognized", sa.Integer(), nullable=False),
    sa.Column("skipped", sa.Integer(), nullable=False),
    sa.Column("attempts", sa.Integer(), nullable=False),
    sa.Column("lease", sa.String(36)),
    sa.Column("after", sa.BigInteger(), nullable=False),
    sa.Column("updated", sa.BigInteger(), nullable=False),
    sa.Index("ix_library_scans", "after", "updated",
             postgresql_where=sa.text("pending IS NULL OR cardinality(pending) > 0")),
)

waits = sa.Table(
    "study_page_waits", Base.metadata,
    sa.Column("run_id", sa.String(36), sa.ForeignKey("agent_runs.id", ondelete="CASCADE"), primary_key=True),
    sa.Column("course_id", sa.String(36), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False),
    sa.Column("after", sa.BigInteger, nullable=False),
    sa.Index("ix_page_wait_due", "after"),
)
