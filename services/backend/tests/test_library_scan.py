"""Exercise queue progress, evidence labels, failures and deletion in PostgreSQL."""
from sqlalchemy import delete, select, update

from learning import library_scan as scan
from learning.db import Asset, sessions
from learning.library_schema import documents, pages, scans
from learning.study_decision import read_page
from learning.study_pages import reference
from learning.study_retrieval import retrieve
from learning.study_tools import inventory
from test_continuity import case  # noqa: F401
from test_practice_chat import student  # noqa: F401
from test_study_guide import asset, local, room  # noqa: F401


def test_low_confidence_is_visible_not_a_guessed_formula():
    header = "level\tblock_num\tpar_num\tline_num\tconf\ttext\n"
    rows = "5\t1\t1\t1\t94\t信息量\n5\t1\t1\t1\t92\t可以表示为\n"
    bad = "5\t1\t1\t1\t17\t伪造数字\n"
    assert scan.confident_text(header + rows + bad) == "信息量可以表示为 〔不清〕"
    assert scan.confident_text(header + rows + bad*5) == ""


def test_scan_one_page_at_a_time_and_discard_lease_after_delete(room, client, monkeypatch):
    owner, cid = room["owner"], room["cid"]
    with sessions.begin() as db:
        aid = asset(db, owner, cid, "", "影印版.pdf")
        scan.enqueue(db, aid, [3, 8, 10])
        total = inventory(db, owner, cid)
        assert total["scanning"] == 1 and total["pages_left"] == 3
    def text(path, page, pdf=None):
        assert pdf is None
        assert path.name == aid
        return "本页介绍拉普拉斯变换的收敛域和单边变换。" if page == 3 else ""
    monkeypatch.setattr(scan, "recognize", text)
    assert scan.run_one()
    with sessions() as db:
        state = inventory(db, owner, cid)
        assert state["recognized"] == 1 and state["pages_left"] == 2
        doc, = retrieve(db, owner, cid, "拉普拉斯变换")
        page, = doc["pages"]
        assert page["ocr"] and page["page"] == 3
        ref = reference(cid, aid, page)
        assert read_page(db, owner, ref)["ocr"]
    result = local(client, "通信原理的拉普拉斯变换在哪一页？")
    assert result["data"]["study_pages"][0]["ocr"]
    assert scan.run_one()
    with sessions() as db:
        status = db.execute(select(scans).where(scans.c.asset_id == aid)).one()
        assert status.pending == [10] and status.skipped == 1 and status.recognized == 1
    old = scan.claim()
    assert scan.claim() is None
    with sessions.begin() as db:
        db.execute(update(scans).where(scans.c.asset_id == aid).values(after=0))
    new = scan.claim()
    assert new["lease"] != old["lease"]
    scan.finish(old, "不能从前一个租约写入")
    with sessions.begin() as db:
        assert not db.scalar(select(pages.c.page).where(pages.c.asset_id == aid, pages.c.page == 10))
        db.execute(delete(Asset).where(Asset.id == aid))
    scan.finish(new, "不能恢复已经删除的资料")
    with sessions() as db:
        assert not db.scalar(select(scans.c.asset_id).where(scans.c.asset_id == aid))
        assert not db.scalar(select(pages.c.page).where(pages.c.asset_id == aid))


def test_lookup_updates_its_own_message_without_resubmission(room, client):
    from learning.study_wait import refresh
    from learning.library_schema import waits
    with sessions.begin() as db:
        aid = asset(db, room["owner"], room["cid"], "", "扫描本.pdf")
        scan.enqueue(db, aid, [5])
    path = "/api/agent/conversations/" + client.post("/api/agent/conversations", json={}).json()["id"]
    found = local(client, "通信原理的相移键控在哪一页？", path=path)
    assert found["data"]["page_wait"] == room["cid"] and "识别" in found["text"]
    scan.finish(scan.claim(), "相移键控的定义是利用不同的相位表示不同的符号。")
    assert refresh()
    assert not refresh()
    chat = client.get(path).json()["messages"]
    assert len(chat) == 2 and chat[-1]["id"] == found["id"]
    assert "page_wait" not in chat[-1]["data"]
    assert chat[-1]["data"]["study_pages"][0]["page"] == 5
    assert chat[-1]["data"]["study_pages"][0]["ocr"]
    with sessions() as db:
        assert not db.scalar(select(waits.c.run_id).where(waits.c.run_id == found["run_id"]))


def test_inline_preview_only_accepts_current_scanned_result(room, client):
    from io import BytesIO
    import struct
    from pypdf import PdfWriter

    pdf, buffer = PdfWriter(), BytesIO()
    pdf.add_blank_page(width=450, height=600)
    pdf.add_blank_page(width=600, height=450)
    pdf.write(buffer)
    aid = client.post("/api/files", params={"name": "数学补充.pdf", "course_id": room["cid"]},
                      content=buffer.getvalue()).raise_for_status().json()["id"]
    body = "对角矩阵的定义是主对角线以外的元素全为零。"
    with sessions.begin() as db:
        db.execute(update(documents).where(documents.c.asset_id == aid).values(state="partial"))
        db.execute(pages.insert().values(asset_id=aid, page=2, body=body, folded=body, ocr=True))
    result = local(client, "通信原理课件里对角矩阵在哪一页？")
    path = f"/api/agent/runs/{result['run_id']}/pages/"
    response = client.get(path + "0/preview")
    assert response.content.startswith(b"\x89PNG") and response.headers["cache-control"] == "no-store"
    assert struct.unpack(">II", response.content[16:24]) == (1200, 900)
    assert client.get(path + "1/preview").status_code == 404
    assert client.get(path + "-1/preview").status_code == 404
    with sessions.begin() as db:
        db.execute(update(pages).where(pages.c.asset_id == aid).values(ocr=False))
    assert client.get(path + "0/preview").status_code == 404
    with sessions.begin() as db:
        db.execute(update(pages).where(pages.c.asset_id == aid).values(ocr=True, body="重新提取了不同的内容"))
    assert client.get(path + "0/preview").status_code == 404
    client.delete("/api/files/" + aid).raise_for_status()


def test_repeated_errors_skip_only_bad_page_and_never_replace_original(room):
    with sessions.begin() as db:
        aid = asset(db, room["owner"], room["cid"], "原生文字", "合并版.pdf")
        scan.enqueue(db, aid, [1, 2])
    scan.finish(scan.claim(), error=True)
    assert scan.claim() is None
    with sessions.begin() as db:
        db.execute(update(scans).where(scans.c.asset_id == aid).values(after=0))
    scan.finish(scan.claim(), error=True)
    scan.finish(scan.claim(), "影像识别不应该覆盖文字")
    with sessions() as db:
        assert db.scalar(select(pages.c.body).where(pages.c.asset_id == aid)) == "原生文字"
        assert db.scalar(select(scans.c.pending).where(scans.c.asset_id == aid)) == []
        assert db.scalar(select(scans.c.skipped).where(scans.c.asset_id == aid)) == 1
