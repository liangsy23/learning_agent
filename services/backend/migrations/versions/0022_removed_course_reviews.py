"""Retire appointments and private practice left behind by older course deletions."""
from alembic import op
import sqlalchemy as sa

revision = "0022"
down_revision = "0021"


def upgrade():
    from learning.advice_schema import preferences
    from learning.followup_api import goals_after_course_removal
    from learning.followup_schema import recommendations

    db = op.get_bind()
    for owner, settings in db.execute(sa.select(preferences.c.owner, preferences.c.settings)):
        goals = settings.get("goals") or []
        linked = {goal["recommendation_id"] for goal in goals if goal.get("recommendation_id")}
        if not linked:
            continue
        live = set(db.scalars(sa.select(recommendations.c.id).where(
            recommendations.c.owner == owner, recommendations.c.id.in_(linked))))
        if linked != live:
            db.execute(preferences.update().where(preferences.c.owner == owner)
                       .values(settings={**settings, "goals": goals_after_course_removal(goals, linked - live)}))
    # Only follow-up sessions carry practice_context. An ordinary course conversation stays accessible.
    # Old OCR excerpts may contain escaped NULs, which break even unrelated PostgreSQL JSON lookups.
    # Normalize the SQL projection only, leaving every saved message untouched.
    db.execute(sa.text(r"""
        UPDATE agent_conversations c SET archived = true
        WHERE NOT c.archived AND EXISTS (
            SELECT 1 FROM agent_runs r
            CROSS JOIN LATERAL (
                SELECT CAST(replace(CAST(r.payload AS text), '\u0000', '\ufffd') AS json) AS payload
            ) clean
            WHERE r.conversation_id = c.id AND r.owner = c.owner
              AND clean.payload -> 'practice_context' IS NOT NULL
              AND clean.payload -> 'source' ->> 'course_id' IS NOT NULL
              AND NOT EXISTS (SELECT 1 FROM courses s WHERE s.owner = c.owner
                  AND s.id = clean.payload -> 'source' ->> 'course_id')
        )
    """))


def downgrade():
    # Reverting a deployment must not reinstate reminders for deleted courses.
    pass
