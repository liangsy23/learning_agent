import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade():
    for name in ("teacher", "location"):
        op.add_column(
            "lessons",
            sa.Column(name, sa.String(120), nullable=False, server_default=""),
        )
    op.add_column("lessons", sa.Column("teaching_week", sa.Integer))
    op.add_column(
        "lessons",
        sa.Column("week_pattern", sa.String(8), nullable=False, server_default="all"),
    )


def downgrade():
    for name in ("week_pattern", "teaching_week", "location", "teacher"):
        op.drop_column("lessons", name)
