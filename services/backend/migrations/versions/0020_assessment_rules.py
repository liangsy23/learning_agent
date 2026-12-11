from alembic import op
import sqlalchemy as sa

revision = "0020"
down_revision = "0019"


def upgrade():
    op.create_table("active_assessment_rules",
        sa.Column("owner", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("declaration", sa.Text, nullable=False),
        sa.Column("course_id", sa.String(36)),
    )


def downgrade():
    op.drop_table("active_assessment_rules")
