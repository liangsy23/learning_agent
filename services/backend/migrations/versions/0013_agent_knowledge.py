from alembic import op
from learning.agent_knowledge_schema import knowledge

revision = "0013"
down_revision = "0012"

def upgrade():
    knowledge.create(op.get_bind())

def downgrade():
    knowledge.drop(op.get_bind())
