"""Course-linked practice history and optional review recommendations."""
from alembic import op
from sqlalchemy import select
from sqlalchemy.orm import Session

from learning.agent_schema import messages, runs
from learning.followup_evidence import record_grade
from learning.followup_schema import attempts, practices, recommendations

revision = "0015"
down_revision = "0014"


def upgrade():
    connection = op.get_bind()
    for table in (attempts, recommendations, practices):
        table.create(connection)
    with Session(bind=connection, join_transaction_mode="create_savepoint") as db:
        query = select(runs, messages.c.data.label("result_data")).join(messages, messages.c.run_id == runs.c.id).where(
            runs.c.engine == "deeptutor", runs.c.capability == "mastery_path", runs.c.state == "completed",
            messages.c.role == "assistant").order_by(messages.c.ordinal)
        for row in db.execute(query.execution_options(yield_per=100)).mappings():
            record_grade(db, row, row["result_data"].get("products", []), row["updated"] // 1000)
        db.commit()


def downgrade():
    for table in (practices, recommendations, attempts):
        table.drop(op.get_bind())
