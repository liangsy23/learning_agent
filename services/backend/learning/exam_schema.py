import sqlalchemy as sa

from .classroom_schema import field, table

exams = table("study_exams", field("topic", sa.Text), field("minutes", sa.Integer),
    sa.Column("source", sa.JSON), sa.Column("delivery", sa.JSON), field("paper", sa.JSON), field("answers", sa.JSON),
    field("revision", sa.Integer), field("started_at", sa.BigInteger), field("ends_at", sa.BigInteger),
    field("state", sa.String(12)), sa.Column("result", sa.JSON), sa.Column("calibration", sa.JSON))
