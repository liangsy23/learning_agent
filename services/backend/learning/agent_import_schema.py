"""Operator grants for private standalone histories, never client-selected URLs."""
import sqlalchemy as sa
from .db import Base

grants = sa.Table("agent_native_import_grants", Base.metadata,
    sa.Column("owner", sa.ForeignKey("users.id"), primary_key=True),
    sa.Column("engine", sa.String(16), primary_key=True),
    sa.Column("origin", sa.String, primary_key=True),
    sa.Column("agent_id", sa.String(240), primary_key=True),
    sa.Column("source_user", sa.String(240), primary_key=True),
)
