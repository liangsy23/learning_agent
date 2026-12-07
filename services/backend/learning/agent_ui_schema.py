"""Last opened conversation is shared; each open client keeps its own view."""
import sqlalchemy as sa
from .db import Base
from . import agent_schema  # Register the conversation foreign-key target.

preferences = sa.Table("agent_view_preferences", Base.metadata,
    sa.Column("owner", sa.ForeignKey("users.id"), primary_key=True),
    sa.Column("conversation_id", sa.ForeignKey("agent_conversations.id"), nullable=False),
)
