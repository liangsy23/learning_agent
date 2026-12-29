"""Exercise 0044 -> 0045 in a private, rolled-back PostgreSQL schema."""
from importlib import import_module
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

from learning.db import engine


def test_upgrade_keeps_legacy_native_ids_and_rejects_lossy_downgrade():
    migration = import_module("migrations.versions.0045_course_native_sessions")
    schema = "scope_test_" + uuid4().hex
    with engine.connect() as connection, Operations.context(MigrationContext.configure(connection)):
        sql = connection.exec_driver_sql
        sql(f"CREATE SCHEMA {schema}")
        sql(f"SET LOCAL search_path TO {schema}")
        sql("""CREATE TABLE agent_native_sessions (
            id text PRIMARY KEY, conversation_id text NOT NULL, engine text NOT NULL, origin text NOT NULL,
            session_id text, synced_order bigint NOT NULL, UNIQUE(conversation_id,engine,origin))""")
        sql("""CREATE TABLE agent_runs (native_ref text REFERENCES agent_native_sessions(id))""")
        sql("INSERT INTO agent_native_sessions VALUES ('ref','conv','qwenpaw','local','legacy',123)")
        sql("INSERT INTO agent_runs VALUES ('ref')")
        migration.upgrade()
        migration.upgrade()  # Fresh installs may have created the new schema in 0010.
        assert sql("""SELECT session_id,synced_order,course_scope FROM agent_native_sessions
                      JOIN agent_runs ON native_ref=id""").one() == ("legacy",123,"")
        unique = sa.inspect(connection).get_unique_constraints("agent_native_sessions")
        assert [constraint["column_names"] for constraint in unique] == [migration.scoped]
        sql("INSERT INTO agent_native_sessions VALUES ('a','conv','qwenpaw','local','new',0,'course-a')")
        with pytest.raises(RuntimeError, match="Course sessions exist"):
            migration.downgrade()
        assert sql("SELECT count(*) FROM agent_native_sessions").scalar_one() == 2
        sql("DELETE FROM agent_native_sessions WHERE id='a'")
        migration.downgrade()
        assert sql("SELECT session_id,synced_order FROM agent_native_sessions").one() == ("legacy",123)
        assert not any(column["name"]=="course_scope"
                       for column in sa.inspect(connection).get_columns("agent_native_sessions"))
