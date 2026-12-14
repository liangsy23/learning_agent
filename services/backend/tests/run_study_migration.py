"""Rehearse upgrades and reversals through 0030 in a disposable PostgreSQL schema."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import uuid4

from sqlalchemy import create_engine, inspect, text


def rehearse():
    if os.getenv("ALAN_ISOLATED_TEST_DB") != "1":
        raise SystemExit("Only run inside a disposable backend QA container.")
    schema = "alan_migration_" + uuid4().hex
    raw = os.environ["DATABASE_URL"]
    admin = create_engine(raw)
    parts = urlsplit(raw)
    params = dict(parse_qsl(parts.query), options="-csearch_path=" + schema)
    url = urlunsplit(parts._replace(query=urlencode(params)))
    isolated = create_engine(url)
    user, asset, activity = (str(uuid4()) for _ in range(3))
    expected = {"source": {"asset_id": asset, "page": 18},
                "product": {"question": "旧题", "answer": 0, "options": ["甲", "乙", "丙", "丁"]},
                "answer": {"choice": 1, "reason": "先猜甲，最后选乙。"}}

    def migrate(action, version):
        subprocess.run([sys.executable, "-m", "alembic", action, version],
                       cwd=Path(__file__).resolve().parents[1], check=True,
                       env={**os.environ, "DATABASE_URL": url}, stdout=subprocess.DEVNULL)
        with isolated.connect() as db:
            assert db.scalar(text("select current_schema()")) == schema
            assert db.scalar(text("select version_num from alembic_version")) == version

    def verify(version):
        with isolated.connect() as db:
            row = db.execute(text("select * from study_activities")).mappings().one()
            actual = {name: row[name] for name in expected}
            assert row["id"] == activity and row["owner"] == user and actual == expected
            digest = hashlib.sha256(json.dumps(actual, sort_keys=True).encode()).hexdigest()[:16]
            for name in ("study_generations", "library_documents", "library_pages"):
                assert inspect(db).has_table(name, schema=schema) == (version == "0025")
            if version == "0025":
                assert row["draft"] is None and row["answered_at"] is None
            else:
                assert "draft" not in row and "answered_at" not in row
            print(version, "preserved", digest)

    with admin.begin() as db:
        db.execute(text("create schema " + schema))
    try:
        migrate("upgrade", "0023")
        with isolated.begin() as db:
            db.execute(text("insert into users (id,name,password_hash) values (:id,'qa','unused')"), {"id": user})
            db.execute(text("insert into assets (id,owner,name,size) values (:id,:owner,'旧版.ppt',123)"),
                       {"id": asset, "owner": user})
            db.execute(text("""insert into study_activities (id,owner,kind,source,product,created,answer)
                        values (:id,:owner,'quiz',cast(:source as json),cast(:product as json),1,cast(:answer as json))"""),
                       {"id": activity, "owner": user, **{k: json.dumps(v) for k, v in expected.items()}})
        verify("0023")
        migrate("upgrade", "0025")
        verify("0025")
        with isolated.begin() as db:
            draft_id = str(uuid4())
            draft = {"choice": 0, "reason": "只写了一半", "revision": 3}
            db.execute(text("update study_activities set answered_at=123456 where id=:id"), {"id": activity})
            db.execute(text("""insert into study_activities (id,owner,kind,source,product,created,draft)
                        values (:id,:owner,'quiz','{}','{}',234567,cast(:draft as json))"""),
                       {"id": draft_id, "owner": user, "draft": json.dumps(draft)})
        for direction, version in (("upgrade", "0026"), ("upgrade", "0027"), ("upgrade", "0028"), ("upgrade", "0029"),
                                   ("upgrade", "0030"), ("downgrade", "0029"), ("downgrade", "0028"), ("downgrade", "0027"), ("downgrade", "0026"),
                                   ("downgrade", "0025"), ("upgrade", "0030")):
            migrate(direction, version)
            with isolated.connect() as db:
                rows = {row.id: row for row in db.execute(text("select * from study_activities")).mappings()}
                assert rows[activity].answer == expected["answer"] and rows[activity].answered_at == 123456
                assert rows[draft_id].draft == draft and rows[draft_id].answered_at is None
                assert inspect(db).has_table("study_guides", schema=schema) == (version >= "0027")
                indexes = {i["name"] for i in inspect(db).get_indexes("library_pages", schema=schema)}
                assert ("ix_library_pairs" in indexes) == (version >= "0028")
                assert inspect(db).has_table("library_scans", schema=schema) == (version >= "0029")
                assert inspect(db).has_table("study_page_waits", schema=schema) == (version >= "0030")
                assert inspect(db).has_table("study_appearances", schema=schema) == (version >= "0026")
                if version >= "0026":
                    assert rows[activity].touched_at == 123456
                    assert rows[draft_id].touched_at is None and rows[draft_id].origin_run is None
                print(version, "preserved draft, original answer and actual submission time")
        migrate("downgrade", "0025")
        with isolated.begin() as db:
            db.execute(text("delete from study_activities where id=:id"), {"id": draft_id})
            db.execute(text("update study_activities set answered_at=null where id=:id"), {"id": activity})
        with isolated.begin() as db:
            db.execute(text("""insert into library_documents (asset_id,revision,state,attempts,after)
                        values (:id,1,'ready',1,0)"""), {"id": asset})
            db.execute(text("insert into library_pages values (:id,18,'授课','授课')"), {"id": asset})
            db.execute(text("delete from assets where id=:id"), {"id": asset})
            for table in ("library_documents", "library_pages"):
                assert db.scalar(text("select count(*) from " + table)) == 0
            print("Asset deletion also removed its index and text")
        migrate("downgrade", "0023")
        verify("0023")
        migrate("upgrade", "0025")
        verify("0025")
    finally:
        isolated.dispose()
        with admin.begin() as db:
            db.execute(text("drop schema " + schema + " cascade"))
        admin.dispose()


if __name__ == "__main__":
    rehearse()
