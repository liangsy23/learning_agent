from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None


def upgrade():
    op.create_table(
        "users",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(80), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(), nullable=False),
    )
    op.create_table(
        "sessions",
        sa.Column("digest", sa.String(64), primary_key=True),
        sa.Column("owner", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("expires", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_sessions_owner", "sessions", ["owner"])
    op.create_table(
        "assets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("name", sa.String(240), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
    )
    op.create_index("ix_assets_owner", "assets", ["owner"])
    op.create_table(
        "runtime_bindings",
        sa.Column("owner", sa.String(36), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("qwenpaw", sa.String(), unique=True, nullable=False),
        sa.Column("deeptutor", sa.String(), unique=True, nullable=False),
        sa.Column("tool_digest", sa.String(64), unique=True, nullable=False),
    )


def downgrade():
    for table in ("runtime_bindings", "assets", "sessions", "users"):
        op.drop_table(table)
