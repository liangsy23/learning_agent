"""Preserve partial native grades and recover previously open partial reviews."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.orm import Session

from learning.agent_schema import TERMINAL_STATES, messages, runs
from learning.followup_evidence import record_grade

revision = "0016"
down_revision = "0015"


def upgrade():
    op.alter_column("mastery_attempts", "correct", existing_type=sa.Boolean(), nullable=True)
    query = sa.select(runs, messages.c.data.label("result_data")).join(messages, messages.c.run_id == runs.c.id).where(
        runs.c.engine == "deeptutor", runs.c.capability == "mastery_path", runs.c.state.in_(TERMINAL_STATES),
        messages.c.role == "assistant").order_by(runs.c.updated, messages.c.ordinal)
    with Session(bind=op.get_bind(), join_transaction_mode="create_savepoint") as db:
        for row in db.execute(query.execution_options(yield_per=100)).mappings():
            products = row["result_data"].get("products", [])
            if row["state"] != "completed" or any((p.get("mastery_grade") or {}).get("result") == "partial" for p in products):
                record_grade(db, row, products, row["updated"] // 1000)
        db.commit()


def downgrade():
    op.execute("DELETE FROM mastery_attempts WHERE correct IS NULL")
    op.alter_column("mastery_attempts", "correct", existing_type=sa.Boolean(), nullable=False)
