from alembic import op
from learning.agent_memory_schema import memory_index

revision = "0014"
down_revision = "0013"

def upgrade():
    memory_index.create(op.get_bind())

def downgrade():
    memory_index.drop(op.get_bind())
