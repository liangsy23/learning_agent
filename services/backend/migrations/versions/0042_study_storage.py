"""Keep audio when removing a course. Save bookmarks, covers and deleted note mappings."""
from alembic import op
import sqlalchemy as sa
from learning import classroom_schema  # register foreign keys
from learning.study_storage import tables

revision = "0042"
down_revision = "0041"


def upgrade():
    op.alter_column("recordings", "lesson_id", existing_type=sa.String(36), nullable=True)
    for table in tables:
        table.create(op.get_bind())
    op.execute("""
        INSERT INTO recording_time_marks (recording_id, offset_ms)
        SELECT recording_id, segment FROM personal_evidence WHERE kind = 'pending_ms'
        UNION SELECT recording_id, offset_ms FROM lesson_marks
        WHERE recording_id IS NOT NULL AND offset_ms IS NOT NULL
    """)


def downgrade():
    conn = op.get_bind()
    if conn.scalar(sa.text("""SELECT EXISTS (SELECT 1 FROM recordings WHERE lesson_id IS NULL)
                        OR EXISTS (SELECT 1 FROM note_trash)""")):
        raise RuntimeError("请先恢复回收站笔记并妥善处理已归档原声，禁止丢失数据。")
    for table in reversed(tables):
        table.drop(conn)
    op.alter_column("recordings", "lesson_id", existing_type=sa.String(36), nullable=False)
