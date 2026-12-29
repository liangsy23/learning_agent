"""Give each course its own native chat, preserving pre-existing session IDs."""
import sqlalchemy as sa
from alembic import op

revision = "0045"
down_revision = "0044"
table = "agent_native_sessions"
legacy = ["conversation_id", "engine", "origin"]
scoped = [*legacy, "course_scope"]


def upgrade():
    # Fresh databases build 0010 from the current SQLAlchemy table definition.
    inspector = sa.inspect(op.get_bind())
    if not any(c["name"] == "course_scope" for c in inspector.get_columns(table)):
        op.add_column(table, sa.Column("course_scope", sa.String(36), nullable=False, server_default=""))
    constraints = inspector.get_unique_constraints(table)
    for constraint in constraints:
        if constraint["column_names"] == legacy:
            op.drop_constraint(constraint["name"], table, type_="unique")
    if not any(c["column_names"] == scoped for c in constraints):
        op.create_unique_constraint("uq_native_session_scope", table, scoped)


def downgrade():
    # Never merge or silently reclassify a live course-specific session.
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM agent_native_sessions WHERE course_scope <> '')")):
        raise RuntimeError("Course sessions exist. Keep revision 0045 or restore the pre-upgrade backup.")
    op.drop_constraint("uq_native_session_scope", table, type_="unique")
    op.create_unique_constraint("agent_native_sessions_conversation_id_engine_origin_key", table, legacy)
    op.drop_column(table, "course_scope")
