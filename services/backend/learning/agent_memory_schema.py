"""Derived native-index receipts. Canonical messages remain the source record."""
import sqlalchemy as sa
from .db import Base
from .agent_schema import messages

memory_index = sa.Table("agent_memory_index", Base.metadata,
    sa.Column("message_id", sa.ForeignKey(messages.c.id, ondelete="CASCADE"), primary_key=True),
    sa.Column("origin", sa.String, primary_key=True),
    sa.Column("owner", sa.ForeignKey("users.id"), nullable=False, index=True),
    sa.Column("sha256", sa.String(64), nullable=False),
    sa.Column("disposition", sa.String(24), nullable=False),
    sa.Column("updated", sa.BigInteger, nullable=False),
)
