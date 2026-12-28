"""Versioned, account-owned reading selections for chat and research."""
from alembic import op
from learning.agent_schema import workspace_snapshots

revision = "0037"
down_revision = "0036"


def upgrade():
    workspace_snapshots.create(op.get_bind())


def downgrade():
    workspace_snapshots.drop(op.get_bind())
