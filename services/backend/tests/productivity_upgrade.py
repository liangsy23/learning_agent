"""Rehearse the fixed 0030 upgrade, without changing existing schemas or student data.

Run this script from services/backend. Use the same explicit loopback guard as the
demo. Old data is written by the actual base version via its FastAPI TestClient.
"""

import io
import os
import secrets
import subprocess
import sys
import tarfile
import tempfile
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from productivity_fixture import build_course, require_lab, seed_student
from sqlalchemy import create_engine, inspect, text

BASE = "f64eb2585925b5143069774d450b6137e289834b"
ROOT = Path(__file__).resolve().parents[1]
HEAD = "0034"


def write_legacy():
    from fastapi.testclient import TestClient

    from learning.auth import hasher
    from learning.db import User, engine, sessions
    from learning.main import app

    require_lab()
    assert Path(sys.modules["learning"].__file__).resolve().is_relative_to(Path.cwd())
    with engine.connect() as conn:
        assert conn.scalar(text("select current_schema()")) == os.environ["ALAN_UPGRADE_SCHEMA"]
        assert conn.scalar(text("select version_num from alembic_version")) == "0030"
    name, secret = "demo-upgrade-" + uuid4().hex[:8], secrets.token_urlsafe(24)
    with sessions.begin() as db:
        db.add(User(name=name, password_hash=hasher.hash(secret)))
    with TestClient(app, headers={"X-Learning-Client": "1"}) as client:
        record = seed_student(client, name, secret, "independent", build_course())
        assert len(record["activities"]) == 2


def snapshot(conn, root):
    """Compare every old row as canonical JSON, plus every binary file, in memory only."""
    tables = {}
    for table in sorted(inspect(conn).get_table_names()):
        if table == "alembic_version":
            continue
        quoted = conn.dialect.identifier_preparer.quote(table)
        rows = list(conn.execute(text(f"SELECT to_jsonb(t)::text FROM {quoted} t ORDER BY 1")).scalars())
        tables[table] = len(rows), sha256("\n".join(rows).encode()).digest()
    files = {f.relative_to(root): sha256(f.read_bytes()).digest() for f in root.rglob("*") if f.is_file()}
    return tables, files


def rehearse():
    from learning.db import engine

    require_lab()
    if not __debug__ or os.getenv("ALAN_ISOLATED_TEST_DB") != "1":
        raise RuntimeError("Enable assertions and ALAN_ISOLATED_TEST_DB in your QA database")
    schema = "alan_upgrade_" + uuid4().hex
    isolated = engine.url.update_query_dict({"options": "-csearch_path=" + schema})
    test_db = create_engine(isolated)
    with tempfile.TemporaryDirectory(prefix="alan-upgrade-") as directory:
        path = Path(directory)
        files = path / "files"
        files.mkdir()
        (files / ".alan-test-only").touch()
        archive = subprocess.check_output(
            [
                "git",
                "archive",
                BASE,
                "services/backend/learning",
                "services/backend/migrations",
                "services/backend/alembic.ini",
                "shared",
            ],
            cwd=ROOT.parents[1],
        )
        with tarfile.open(fileobj=io.BytesIO(archive)) as bundle:
            bundle.extractall(path, filter="data")
        legacy = path / "services/backend"
        env = dict(
            os.environ,
            FILE_ROOT=str(files),
            ALAN_UPGRADE_SCHEMA=schema,
            DATABASE_URL=isolated.render_as_string(hide_password=False),
        )

        def run(base, *args):
            subprocess.run(
                [sys.executable, *args], cwd=base, env={**env, "PYTHONPATH": str(base)}, check=True
            )

        def migrate(base, target="head", action="upgrade"):
            run(base, "-m", "alembic", action, target)
            with test_db.connect() as db:
                assert db.scalar(text("select current_schema()")) == schema
                assert db.scalars(text("select version_num from alembic_version")).all() == [
                    ("0030" if base == legacy else HEAD) if target == "head" else target
                ]
                return snapshot(db, files)

        with engine.begin() as db:
            db.execute(text("CREATE SCHEMA " + schema))
        try:
            with test_db.connect() as db:
                assert db.scalar(text("select current_schema()")) == schema
                assert not inspect(db).get_table_names()
            run(legacy, "-m", "alembic", "heads")
            migrate(legacy)
            run(legacy, str(Path(__file__).resolve()), "--seed-legacy")
            with test_db.connect() as db:
                old_tables, old_files = snapshot(db, files)
            assert [old_tables[t][0] for t in ("users", "assets", "recordings", "study_activities")] == [
                1,
                7,
                1,
                2,
            ]
            assert len(old_files) >= 9
            run(ROOT, "-m", "alembic", "heads")
            after = migrate(ROOT)
            assert after[1] == old_files and len(after[0]) > len(old_tables)
            assert {k: after[0][k] for k in old_tables} == old_tables
            assert after == migrate(ROOT)
            # No new records have been written yet. Never downgrade a live database.
            assert (old_tables, old_files) == migrate(ROOT, "0030", "downgrade")
            assert after == migrate(ROOT)
            print(
                f"PASS 0030 -> {HEAD} twice -> 0030 -> {HEAD}. "
                f"Unchanged: {len(old_tables)} tables, {sum(c for c, _ in old_tables.values())} rows, "
                f"{len(old_files) - 1} files. Added: {len(after[0]) - len(old_tables)} tables."
            )
        finally:
            test_db.dispose()
            with engine.begin() as db:
                db.execute(text("DROP SCHEMA " + schema + " CASCADE"))


if __name__ == "__main__":
    if sys.argv[1:] == ["--seed-legacy"]:
        write_legacy()
    elif len(sys.argv) == 1:
        rehearse()
    else:
        raise SystemExit("Run without arguments in the dedicated test database.")
