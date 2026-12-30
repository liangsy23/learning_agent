import base64
import io

import pytest
from fastapi import HTTPException
from PIL import Image

from learning.workbook import Grade, checked_grade, jpeg


@pytest.mark.parametrize("mismatch", [
    dict(status="mistakes", mistakes=[]),
    dict(status="correct", equations=["17x-23=62", "x=4"]),
    dict(status="mistakes", equations=["17x-23=62", "x=5"], mistakes=[
        dict(region=1, wrong="x=5", correct="x=4", reason="err", solution="err")
    ]),
])
def test_never_mark_or_erase_on_conflicting_result(mismatch):
    result = checked_grade(Grade(**{"summary": "test", "mistakes": [], **mismatch}))
    assert result.status == "uncertain" and not result.mistakes


def test_grade_verified_and_does_not_leak_intermediate_equations():
    result = checked_grade(Grade(status="correct", summary="OK", mistakes=[], equations=["17x-23=62","x=5"]))
    assert result.status == "correct"
    assert "equations" not in result.model_dump()


@pytest.mark.parametrize("bad", ["https://example.invalid/", "data:image/jpeg;base64,ZmFrZQ=="])
def test_reject_non_crops(bad):
    with pytest.raises(HTTPException) as exc:
        jpeg(bad)
    assert exc.value.status_code == 422


def test_clean_crop():
    raw = io.BytesIO()
    Image.new("RGB", (65, 24), "white").save(raw, "JPEG")
    clean = jpeg("data:image/jpeg;base64," + base64.b64encode(raw.getvalue() + b"PRIVATE").decode())
    image = base64.b64decode(clean.split(",")[1])
    assert b"PRIVATE" not in image and Image.open(io.BytesIO(image)).size == (65, 24)


@pytest.mark.parametrize("text,expected", [
    ("帮我记到我的高数错题本，写错的那步也要留着。","高数错题本"),
    ("把写错的步骤记录到《高数错题本》里","高数错题本"),
    ("请写进我的错题集","错题集"),
    ("这次先不要保存到错题本",""),
    ("你能帮我记到高数错题本吗？",""),
    ("把最后一行的符号保留，记到高等数学错题本","高等数学错题本"),
])
def test_authorized_note_name(text, expected):
    from learning.workbook_review import destination
    assert destination(text) == expected


def test_note_undo_is_local_and_owner_bound(accounts, monkeypatch):
    from types import SimpleNamespace
    from uuid import uuid4, UUID
    from fastapi import HTTPException
    from sqlalchemy import select
    from learning import note_additions as ledger, workspace as ws
    from learning.db import User, sessions
    old = "自行整理"
    doc = dict(title="线代错题本", content=old, revision=1, id=str(uuid4()), source={})
    monkeypatch.setattr(ws, "note_list", lambda db,owner:[doc])
    monkeypatch.setattr(ws, "lookup", lambda *a, **kw:dict(origin="local", document="test"))
    monkeypatch.setattr(ws, "upstream", lambda *a, **kw:dict(doc))
    monkeypatch.setattr(ws, "get_note", lambda *a:dict(doc))
    def edit(db,owner,key,body):
        assert body.revision == doc["revision"]
        doc.update(content=body.content, revision=body.revision+1)
        db.commit()
    monkeypatch.setattr(ws,"edit",edit)
    with sessions() as db:
        ids = [db.scalar(select(User.id).where(User.name==n)) for n in accounts[0]]
        user, other = [SimpleNamespace(id=x) for x in ids]
        db.execute(ws.notes.insert().values(id=doc["id"],owner=user.id,origin="local",document="test",source={}))
        def add(op, part):
            return ledger.append(db, user.id, op, "a"*64, doc["title"], part, {})
        with pytest.raises(HTTPException,match="已经在"):
            add("already",old)
        k=UUID(add("first","负号")["id"])
        assert add("first","负号")["id"] == str(k)
        with pytest.raises(HTTPException) as e:
            ledger.undo(k,other,db)
        assert e.value.status_code==404
        doc["content"]+="\n\n我的补充"
        assert ledger.undo(k,user,db)["content"]==old+"\n\n我的补充"
        assert ledger.undo(k,user,db)["content"]==doc["content"]
        k=UUID(add("again","负号")["id"])
        doc["content"]=doc["content"].replace("负号","我新写的符号")
        with pytest.raises(HTTPException) as e:
            ledger.undo(k,user,db)
        assert e.value.status_code==409 and doc["content"].endswith("我新写的符号")
