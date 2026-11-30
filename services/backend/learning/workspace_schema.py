"""Backend references to DeepTutor content and student learning evidence."""

import sqlalchemy as sa

from .classroom_schema import field, ref, table

notes = table(
    "workspace_notes",
    field("origin", sa.String),
    field("document", sa.String),
    field("source", sa.JSON),
)
materials = table(
    "workspace_materials",
    ref("asset_id", "assets"),
    field("origin", sa.String),
    field("upstream", sa.String),
    field("pages", sa.Integer),
    field("unit", sa.String),
    sa.UniqueConstraint("asset_id", "origin"),
)
activities = table(
    "study_activities",
    field("kind", sa.String(16)),
    field("source", sa.JSON),
    field("product", sa.JSON),
    field("created", sa.BigInteger),
    sa.Column("answer", sa.JSON),
    ref("recording_id", "recordings", True),
)
