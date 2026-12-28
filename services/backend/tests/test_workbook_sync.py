from uuid import uuid4


def test_editable_replay_and_conflict(accounts, client):
    names, password = accounts
    def login(i):
        client.post("/api/login", json={"name": names[i], "password": password}).raise_for_status()
    login(0)
    key = "test-" + uuid4().hex
    route = "/api/workbook/books/" + key
    stroke = {"id":"s1", "points":[[34,52],[46,100]], "color":"#65ffc335", "width":3.6, "mark":True}
    sheet = {"id":"page-1","paper":"dots","strokes":[stroke],"corrections":[{"ids":["s1"]}]}
    book = {"id": key,"name":"第 9 章","pages":[sheet],"at":0,"split":45,"updated":1234,
            "sources":[{"page":18,"asset_id":"external-ref"}]}
    data = {"id":key,"book":book,"revision":0,"operation_id":str(uuid4())}
    def save(body):
        return client.put(route,json=body)
    stale = {"X-Alan-Account-Scope": "0" * 64}
    assert client.put(route, json=data, headers=stale).status_code == 403
    assert client.get("/api/workbook/books", headers=stale).status_code == 403
    assert save(data).raise_for_status().json()["revision"] == 1
    assert save(data).json()["revision"] == 1
    assert save({**data,"book":{**book,"name":"tampered"}}).status_code == 409
    changed = {**data,"revision":1,"operation_id":str(uuid4()),"book":{**book,"name":"订正稿"}}
    assert save(changed).json()["revision"] == 2
    assert save(data).json()["revision"] == 1
    assert save({**changed,"operation_id":str(uuid4())}).status_code == 409
    saved = client.get(route).json()
    assert saved["revision"] == 2 and saved["book"]["name"] == "订正稿"
    assert saved["book"]["pages"] == [sheet]
    assert saved["book"]["sources"] == book["sources"]
    login(1)
    assert client.get(route).status_code == 404
    assert client.get("/api/workbook/books").json() == []
    assert save(changed).status_code == 409
    assert save(data).json()["revision"] == 1
    login(0)
    assert client.get(route).json() == saved


def test_requirement_history_uses_original_sources(accounts, client, monkeypatch):
    """Later amendments must not replace an earlier answer or expose another user's data."""
    from learning import workbook
    from learning.db import User, sessions
    from sqlalchemy import select
    import httpx
    names, password = accounts
    client.post("/api/login", json={"name": names[0], "password": password}).raise_for_status()
    key = uuid4().hex
    path = "/api/workbook/requirements/" + key
    source = {"asset_id": str(uuid4()), "page": 18, "name": "untrusted"}
    monkeypatch.setattr(workbook.terra, "target", lambda owner: (httpx.URL("http://localhost/"), "fixture", "test"))
    monkeypatch.setattr(workbook, "measure", lambda *args: None)
    with sessions() as db:
        user = db.scalar(select(User).where(User.name == names[0]))
        owner = user.id
        for amount in ("100 Ω", "75 Ω"):
            def resolve(session, owner_id, ref):
                assert owner_id == owner and ref.page == 18
                return dict(name="lecture.pdf", page=18, excerpt=amount)

            def post(url, json, **kwargs):
                assert amount in json["messages"][-1]["content"]
                return httpx.Response(200, request=httpx.Request("POST", url),
                    json={"choices":[{"message":{"content":amount},"finish_reason":"stop"}]})

            monkeypatch.setattr(workbook, "resolve", resolve)
            monkeypatch.setattr(workbook.httpx, "post", post)
            body = workbook.Question(mode="ask", prompt="核对", book_id=key, sources=[source])
            assert workbook.answer(body, user, db)["text"] == amount
    rows = client.get(path).raise_for_status().json()
    assert [r["text"] for r in rows] == ["75 Ω", "100 Ω"]
    assert rows[0]["sources"][0]["name"] == "lecture.pdf"
    assert rows[0]["sources"][0]["revision"] != rows[1]["sources"][0]["revision"]
    client.post("/api/login", json={"name": names[1], "password": password}).raise_for_status()
    assert client.get(path).json() == []
