import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"


def upgrade():
    op.add_column("assets", sa.Column("course_id", sa.String(36)))
    op.add_column("assets", sa.Column("lesson_id", sa.String(36)))
    op.create_foreign_key(
        "fk_assets_course", "assets", "courses", ["course_id"], ["id"], ondelete="SET NULL"
    )
    op.create_foreign_key(
        "fk_assets_lesson", "assets", "lessons", ["lesson_id"], ["id"], ondelete="SET NULL"
    )
    op.execute(sa.text("""
        WITH legacy_links AS (
            SELECT a.id AS asset_id,
                   MIN(l.course_id) AS course_id,
                   CASE WHEN COUNT(*) = 1 THEN MIN(l.id) END AS lesson_id
              FROM assets AS a
              JOIN lessons AS l ON l.material_id = a.id AND l.owner = a.owner
              JOIN courses AS c ON c.id = l.course_id AND c.owner = a.owner
             GROUP BY a.id
            HAVING COUNT(DISTINCT l.course_id) = 1
        )
        UPDATE assets AS a
           SET course_id = links.course_id, lesson_id = links.lesson_id
          FROM legacy_links AS links
         WHERE a.id = links.asset_id
    """))


def downgrade():
    op.drop_constraint("fk_assets_lesson", "assets", type_="foreignkey")
    op.drop_constraint("fk_assets_course", "assets", type_="foreignkey")
    op.drop_column("assets", "lesson_id")
    op.drop_column("assets", "course_id")
