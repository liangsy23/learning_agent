"""Permit one confirmed DeepTutor research job alongside the main chat."""
from alembic import op
import sqlalchemy as sa

revision = "0040"
down_revision = "0039"
active = sa.text("state IN ('queued','running','recovering','waiting_input','cancelling')")


def upgrade():
    op.drop_index("uq_agent_active_conversation", table_name="agent_runs")
    op.create_index("uq_agent_active_conversation", "agent_runs", ["conversation_id", "engine"],
                    unique=True, postgresql_where=active)


def downgrade():
    # Do not discard a running job to make the old index fit. A conflicting
    # downgrade rolls back until both workers have drained.
    op.drop_index("uq_agent_active_conversation", table_name="agent_runs")
    op.create_index("uq_agent_active_conversation", "agent_runs", ["conversation_id"],
                    unique=True, postgresql_where=active)
