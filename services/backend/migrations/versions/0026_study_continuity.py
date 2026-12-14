"""Track student actions separately from the creation of a generated activity."""
from alembic import op
import sqlalchemy as sa

revision = "0026"
down_revision = "0025"


def upgrade():
    for column in (
        sa.Column("touched_at", sa.BigInteger),
        sa.Column("reflection", sa.JSON(none_as_null=True)),
        sa.Column("origin_run", sa.String(36)),
        sa.Column("variant_of", sa.String(36)),
    ):
        op.add_column("study_activities", column)
    # A timestamp on a generated question proves nothing about the student.
    # Recover only actual submissions. Old drafts remain accessible as before.
    op.execute("UPDATE study_activities SET touched_at = answered_at WHERE answered_at IS NOT NULL")
    op.execute("""
        UPDATE study_activities AS a SET origin_run = r.id
        FROM agent_messages m
        JOIN agent_runs r ON r.id = m.run_id AND r.conversation_id = m.conversation_id
        CROSS JOIN LATERAL json_array_elements_text(
            CASE WHEN json_typeof(m.data->'activity_ids') = 'array'
                THEN m.data->'activity_ids' ELSE '[]'::json END
        ) AS x(id)
        WHERE m.role = 'assistant' AND r.owner = a.owner AND a.id = x.id
    """)
    op.create_index("ix_study_owner_touch", "study_activities", ["owner", "touched_at", "id"],
                    postgresql_where=sa.text("touched_at IS NOT NULL"))
    op.create_table(
        "study_appearances",
        sa.Column("owner", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("key", sa.String(36), primary_key=True),
        sa.Column("seen", sa.Integer, nullable=False),
        sa.Column("previous_seen", sa.BigInteger),
        sa.Column("last_seen", sa.BigInteger, nullable=False),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("until", sa.BigInteger, nullable=False),
        sa.Column("expires", sa.BigInteger, nullable=False),
    )
    op.create_index("ix_appearance_owner_seen", "study_appearances", ["owner", "last_seen"])


def downgrade():
    op.drop_table("study_appearances")
    op.drop_index("ix_study_owner_touch", table_name="study_activities")
    for name in ("variant_of", "origin_run", "reflection", "touched_at"):
        op.drop_column("study_activities", name)
