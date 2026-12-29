"""Real PostgreSQL and HTTP with synthetic, mutable course assignments."""
from io import BytesIO
from uuid import uuid4
from zipfile import ZipFile

from sqlalchemy import delete, select, update

from learning import library_index as library
from learning.classroom_schema import courses, terms
from learning.db import Asset, Binding, User, sessions
from learning.library_search import local_excerpts, requested_page
from learning.library_schema import documents, pages
from learning.workspace import clean_preview

SEARCH = "/api/workspace/library-search"


def test_broken_pdf_character_does_not_drop_the_page_or_the_document(monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(library, "extract", lambda *_: iter([
        "数学\ud835\udc00", "a\ud835b\x00c", "下一页正常"]))
    records, state, _ = library._collect(SimpleNamespace(id="math", name="公式.pdf"), None)
    assert state == "partial"
    assert [p["body"] for p in records] == ["数学𝐀", "a�b c", "下一页正常"]
    assert all(p["body"].encode("utf-8") and p["folded"].encode("utf-8") for p in records)


def test_misnamed_binary_slide_uses_the_bound_converter(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from learning import workspace
    monkeypatch.setenv("FILE_ROOT", str(tmp_path))
    f = tmp_path / "slide"
    f.write_bytes(bytes.fromhex("d0cf11e0a1b11ae1"))
    a = SimpleNamespace(id="slide", name="大纲.pptx")
    calls = []
    def preview(origin, asset):
        calls.append((origin, asset))
        return b"converted"
    monkeypatch.setattr(workspace, "convert_slide", preview)
    monkeypatch.setattr(library, "extract", lambda path, suffix, data, scans=None: [f"{suffix} {data.decode()}"])
    rows, state, data = library._collect(a, "mine")
    assert calls == [("mine", a)] and state == "ready" and data == b"converted"
    assert rows[0]["body"] == ".ppt converted"
    f.write_bytes(synthetic_slides())
    assert not library.binary_slides(a)


def synthetic_slides():
    buf = BytesIO()
    with ZipFile(buf, "w") as z:
        z.writestr("ppt/presentation.xml", """<p:presentation xmlns:p="p" xmlns:r="r">
            <p:sldIdLst><p:sldId id="256" r:id="two"/><p:sldId id="257" r:id="one"/></p:sldIdLst>
            </p:presentation>""")
        z.writestr("ppt/_rels/presentation.xml.rels", """<Relationships>
            <Relationship Id="one" Type="rel/slide" Target="slides/slide1.xml"/>
            <Relationship Id="two" Type="rel/slide" Target="slides/slide2.xml"/></Relationships>""")
        for n, text in enumerate(["雪 松回声", "青石海棠"], 1):
            z.writestr(f"ppt/slides/slide{n}.xml", f'<p xmlns="drawing"><t>{text}</t></p>')
    return buf.getvalue()


def take(key):
    with sessions.begin() as db:
        lease = str(uuid4())
        asset = db.get(Asset, key)
        assert db.execute(update(documents).where(documents.c.asset_id == key).values(
            lease=lease, state="indexing", attempts=1)).rowcount
        return asset, lease, None, 1


def test_page_order_assignment_and_cascade(client, accounts):
    users, pw = accounts
    def login(index):
        client.post("/api/login", json={"name": users[index], "password": pw}).raise_for_status()

    login(0)
    with sessions.begin() as db:
        owner = db.scalar(select(User.id).where(User.name == users[0]))
        term, first, second = (str(uuid4()) for _ in range(3))
        db.execute(terms.insert().values(id=term, owner=owner, name="秋"))
        db.execute(courses.insert(), [dict(id=k, owner=owner, name=n, term_id=term)
                                    for k, n in [(first, "信号"), (second, "信息论")]])
    key = client.post("/api/files", params={"name": "离散信道.pptx", "course_id": first},
                      content=synthetic_slides()).json()["id"]
    def query(**kw):
        return client.get(SEARCH, params={"q": "雪松回声", **kw}).json()

    assert query(detail=True) == {"matches": [], "pending": 1, "incomplete": 0}
    work = take(key)
    library.process(*work)
    assert query(course_id=first)[0]["source"]["page"] == 2
    assert query(course_id=second) == []
    assert query(q="青石海棠")[0]["source"]["page"] == 1
    assert query(detail=True)["pending"] == 0
    with sessions() as db:
        assert local_excerpts(db, owner, [key], "课件第2页讲什么")[0]["page"] == 2
        assert not local_excerpts(db, owner, [key], "课件第3页讲什么")
    client.patch(f"/api/files/{key}/assignment", json={"course_id": second}).raise_for_status()
    assert query(course_id=second)[0]["source"]["course_id"] == second
    assert query(course_id=first) == []
    login(1)
    assert query() == [] and query(detail=True)["pending"] == 0
    login(0)
    client.delete("/api/files/" + key).raise_for_status()
    library.process(*work)  # late parser cannot restore a deleted file
    assert query() == []
    with sessions() as db:
        for table in (pages, documents):
            assert not db.scalar(select(table.c.asset_id).where(table.c.asset_id == key))


def test_skip_snapshots_and_requeue_old_files(client, accounts):
    users, pw = accounts
    client.post("/api/login", json={"name": users[0], "password": pw}).raise_for_status()
    key = client.post("/api/files", params={"name": "中文.txt"}, content="编码器".encode("gb18030")).json()["id"]
    with sessions.begin() as db:
        db.execute(delete(documents).where(documents.c.asset_id == key))
        db.execute(update(Asset).where(Asset.id == key).values(internal_snapshot=True))
        library._seed(db)
        assert db.scalar(select(documents.c.asset_id).where(documents.c.asset_id == key)) is None
        db.execute(update(Asset).where(Asset.id == key).values(internal_snapshot=False))
        # Other tests may have inserted more than one batch.
        library._seed(db)
    library.process(*take(key))
    assert client.get(SEARCH, params={"q": "编码器"}).json()[0]["source"]["asset_id"] == key
    with sessions.begin() as db:
        db.execute(update(Asset).where(Asset.id == key).values(internal_snapshot=True))
    assert not client.get(SEARCH, params={"q": "编码器"}).json()
    assert client.put("/api/workspace/reading-state", json={"source": {"asset_id": key}}).status_code == 404
    assert client.get(f"/api/workspace/materials/{key}/pdf").status_code == 404


def test_math_and_markup_keep_intervening_words():
    text = clean_preview('<p class="s">当 $p<0.5$ 时</p>\n青石海棠校准\n当 $p>0.5$ 时\n黄铜书签校准')
    assert all(x in text for x in ("p<0.5", "青石海棠校准", "p>0.5", "黄铜书签校准"))
    assert "<p" not in text
    assert requested_page("请读第18页") == 18
    assert requested_page("比较第1页和第2页") is None
    assert requested_page("p=1") is None


def test_wait_for_tutor_binding_before_converting_legacy_slides(client, accounts):
    from learning.auth import digest
    users, password = accounts
    client.post("/api/login", json={"name": users[0], "password": password}).raise_for_status()
    key = client.post("/api/files?name=chapter.ppt", content=b"offline").json()["id"]
    library.process(*take(key))
    result = client.get(SEARCH, params={"q": "旧版", "detail": True}).json()
    assert result["incomplete"] == 1 and not result["pending"]
    origin = "http://tutor-" + uuid4().hex
    with sessions.begin() as db:
        doc = db.execute(select(documents).where(documents.c.asset_id == key)).first()
        assert doc.state == "unbound" and not doc.attempts and not doc.lease
        db.add(Binding(owner=db.get(Asset, key).owner, qwenpaw="http://qp-" + uuid4().hex,
                       deeptutor=origin, tool_digest=digest(uuid4().hex)))
        # Make this one item first, independent of upload order in other tests.
        db.execute(update(documents).where(documents.c.asset_id == key).values(after=-1))
    asset, lease, tutor, attempt = library.claim()
    assert asset.id == key and lease and tutor == origin and attempt == 1
    client.delete("/api/files/" + key).raise_for_status()


def test_slow_legacy_preview_keeps_uploads_moving_and_saves_once(client, accounts, monkeypatch):
    from learning import workspace
    from learning.auth import digest
    users, password = accounts
    client.post("/api/login", json={"name": users[0], "password": password}).raise_for_status()
    key = client.post("/api/files?name=lecture.pptx", content=bytes.fromhex("d0cf11e0a1b11ae1")).json()["id"]
    a, lease, _, _ = take(key)
    origin = "http://isolated-preview-" + uuid4().hex
    with sessions.begin() as db:
        db.add(Binding(owner=a.owner, qwenpaw="http://isolated-" + uuid4().hex, deeptutor=origin, tool_digest=digest(uuid4().hex)))
    library.process(a, lease, origin, 1)
    slow = library.claim(render=True)
    assert slow[0].id == key and slow[2] == origin and library.claim(render=True) is None
    another = client.post("/api/files?name=more.txt", content=b"fresh notes").json()["id"]
    library.process(*take(another))
    with sessions() as db:
        assert db.scalar(select(documents.c.state).where(documents.c.asset_id == another)) == "ready"
        assert db.scalar(select(documents.c.state).where(documents.c.asset_id == key)) == "rendering"
    called = []
    def convert(origin, asset):
        called.append((origin, asset.id))
        return b"%PDF-test"
    monkeypatch.setattr(workspace, "background_slide", convert)
    monkeypatch.setattr(library, "extract", lambda *_: ["封面", "信道模型"])
    library.process(*slow, render=True)
    with sessions() as db:
        assert workspace.slide_pdf(origin, a, db) == b"%PDF-test"
        assert db.scalar(select(pages.c.body).where(pages.c.asset_id == key, pages.c.page == 2)) == "信道模型"
    assert called == [(origin, key)]


def test_tutor_outage_preserves_local_results_without_a_request_per_note(client, accounts, monkeypatch):
    import httpx
    from learning.auth import digest
    from learning.library_search import search
    from learning.workspace_schema import notes

    users, password = accounts
    client.post("/api/login", json={"name": users[0], "password": password}).raise_for_status()
    key = client.post("/api/files?name=search.txt", content="课件校准词".encode()).json()["id"]
    library.process(*take(key))
    calls = []
    def unavailable(request):
        calls.append(request.url.path)
        raise httpx.ConnectError("offline")
    http = httpx.Client(transport=httpx.MockTransport(unavailable))
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: http)
    with sessions.begin() as db:
        owner = db.get(Asset, key).owner
        origin = "http://tutor-" + uuid4().hex
        db.add(Binding(owner=owner, qwenpaw="http://qp-" + uuid4().hex, deeptutor=origin,
                       tool_digest=digest(uuid4().hex)))
        db.flush()
        db.execute(notes.insert(), [dict(id=str(uuid4()), owner=owner, origin=origin,
                                        document=str(uuid4()), source={}) for _ in range(50)])
        result = search(db.get(User, owner), db, q="校准词", detail=True)
    assert calls == ["/api/documents"]
    assert result["incomplete"] == 50 and result["matches"][0]["source"]["asset_id"] == key
