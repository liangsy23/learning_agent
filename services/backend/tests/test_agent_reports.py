from learning.agent_reports import report_document


def test_native_html_references_become_data_and_body_math_and_code_survive():
    body = '# RC\n\n\\(\\tau=RC\\)\n\n```mermaid\ngraph TD; A-->B;\n```\n'
    original = body + '<details id="references" open><summary>参考资料</summary><a href="https://example.org/a">A &amp; B</a><a href="javascript:alert(1)">unsafe</a><a href="https://example.org/a">duplicate</a></details>'
    result = report_document(original)
    assert result == {"title":"RC","markdown":body.strip(),"references":[{"url":"https://example.org/a","title":"A & B"}]}


def test_arbitrary_html_is_left_as_untrusted_markdown_for_the_sanitizing_viewer():
    result = report_document('# Test\n\n<script>alert(1)</script>')
    assert result['references'] == []
    assert '<script>' in result['markdown']


def test_deduplicated_reference_urls_keep_each_native_citation_anchor():
    text = '<details id="references"><li id="ref-one"><a href="https://example.org/">A</a></li><li id="ref-two"><a href="https://example.org/">A again</a></li></details>'
    assert report_document(text)['references'] == [{'url':'https://example.org/','title':'A','anchors':['ref-one','ref-two']}]


def test_report_grant_is_for_one_student_and_one_message(accounts):
    import pytest
    from types import SimpleNamespace
    from uuid import uuid4
    from fastapi import HTTPException, Response
    from sqlalchemy import select
    from learning.db import User, sessions
    from learning.agent_store import append_message, create_conversation
    from learning.report_shares import Grant, grant, read_shared, revoke

    names, _ = accounts
    cid, mid, private = uuid4(), uuid4(), uuid4()
    with sessions.begin() as db:
        a,b = [SimpleNamespace(id=db.scalar(select(User.id).where(User.name == name))) for name in names]
        create_conversation(db, a.id, cid, "学期项目")
        append_message(db, str(cid), mid, "assistant", "# 本次报告\n正文", {"products":[{"research_report":{"partial":False}}]})
        append_message(db, str(cid), private, "user", "另外的个人记事")
    with sessions() as db:
        with pytest.raises(HTTPException) as denied_private:
            grant(cid, private, Grant(name=names[1]), a, db)
        assert denied_private.value.status_code == 404
        approved = grant(cid, mid, Grant(name=names[1]), a, db)
        assert grant(cid, mid, Grant(name=names[1]), a, db) == approved
        response = Response()
        assert read_shared(approved["id"], b, db, response) == report_document("# 本次报告\n正文")
        assert response.headers["Cache-Control"] == "private, no-store"
        with pytest.raises(HTTPException) as denied_revoke:
            revoke(cid, mid, approved["id"], b, db)
        assert denied_revoke.value.status_code == 404
        revoke(cid, mid, approved["id"], a, db)
        with pytest.raises(HTTPException) as revoked:
            read_shared(approved["id"], b, db, Response())
        assert revoked.value.status_code == 404


def test_share_pins_only_the_selected_revision(accounts, monkeypatch, tmp_path):
    from hashlib import sha256
    from types import SimpleNamespace
    from uuid import uuid4
    import pytest
    from fastapi import HTTPException, Response
    from sqlalchemy import select
    from learning.agent_store import append_message, create_conversation, enqueue
    from learning.db import Asset, Binding, User, sessions
    from learning.report_shares import Grant, grant, preview_revision, read_shared, recipients, revoke, versions

    monkeypatch.setenv("FILE_ROOT", str(tmp_path))
    cid, mid, original_file, draft = (str(uuid4()) for _ in range(4))
    with sessions() as db:
        a,b = [SimpleNamespace(id=db.scalar(select(User.id).where(User.name == name))) for name in accounts[0]]
        db.add(Binding(owner=a.id, qwenpaw="http://a-"+a.id, deeptutor="http://b-"+a.id, tool_digest=a.id))
        db.flush()
        create_conversation(db,a.id,cid,"项目")
        append_message(db,cid,mid,"assistant","# 旧版\n3.30 V",{"products":[{"research_report":{"partial": False}}]})
        rid = str(uuid4())
        enqueue(db,a.id,cid,rid,"把报告修订为 5.00 V，保存在 final.md", "qwenpaw","chat",{})
        files = []
        for fid,name,body in ((original_file,"final.md","# 修订稿\n5.00 V"), (draft,"private.md","# 私人笔记\n秘密")):
            raw = body.encode()
            (tmp_path / fid).write_bytes(raw)
            db.add(Asset(id=fid,owner=a.id,name=name,size=len(raw)))
            files.append({"id":fid,"name":name,"size":len(raw),"sha256":sha256(raw).hexdigest()})
        append_message(db,cid,uuid4(),"assistant","已保存",{"files":files},run=rid)
        db.commit()
        assert [item["file_id"] for item in versions(cid,mid,a,db)] == [None,original_file]
        assert preview_revision(cid,mid,original_file,a,db,Response())["markdown"].endswith("5.00 V")
        with pytest.raises(HTTPException) as denied:
            preview_revision(cid,mid,original_file,b,db,Response())
        assert denied.value.status_code == 404
        with pytest.raises(HTTPException):
            grant(cid,mid,Grant(name=accounts[0][1]),a,db,file_id=draft)
        root = grant(cid,mid,Grant(name=accounts[0][1]),a,db)
        share = grant(cid,mid,Grant(name=accounts[0][1]),a,db,file_id=original_file)
        assert recipients(cid,mid,a,db,file_id=original_file) == [share]
        assert share != root and grant(cid,mid,Grant(name=accounts[0][1]),a,db,file_id=original_file) == share
        with pytest.raises(HTTPException):
            read_shared(share["id"],a,db,Response())
        assert read_shared(root["id"],b,db,Response())["markdown"].endswith("3.30 V")
        assert read_shared(share["id"],b,db,Response())["markdown"].endswith("5.00 V")
        revoke(cid,mid,root["id"],a,db)
        assert recipients(cid,mid,a,db,file_id=original_file) == [share]
        (tmp_path/original_file).write_bytes(b"changed")
        with pytest.raises(HTTPException):
            read_shared(share["id"],b,db,Response())
        revoke(cid,mid,share["id"],a,db,file_id=original_file)
