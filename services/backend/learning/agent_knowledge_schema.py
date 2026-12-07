import sqlalchemy as sa
from .db import Base

knowledge = sa.Table("agent_knowledge", Base.metadata,
    sa.Column("id", sa.String(36), primary_key=True),
    sa.Column("owner", sa.ForeignKey("users.id"), nullable=False, index=True),
    sa.Column("title", sa.String(160), nullable=False),
    sa.Column("origin", sa.String, nullable=False),
    sa.Column("native_name", sa.String(180), nullable=False),
    sa.Column("native_id", sa.String),
    sa.Column("assets", sa.JSON, nullable=False),
    sa.Column("fingerprint", sa.String(64), nullable=False),
    sa.Column("state", sa.String(24), nullable=False),
    sa.Column("error", sa.String(400), nullable=False),
    sa.Column("progress", sa.JSON, nullable=False),
    sa.Column("task_id", sa.String),
    sa.Column("created", sa.BigInteger, nullable=False),
    sa.Column("updated", sa.BigInteger, nullable=False),
    sa.Column("lease", sa.String(36)),
    sa.Column("lease_until", sa.BigInteger, nullable=False),
    sa.UniqueConstraint("origin", "native_name"),
)
