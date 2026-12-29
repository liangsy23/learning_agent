from datetime import datetime, timezone
import time
from uuid import uuid4

import pytest
from sqlalchemy import select,update
from learning.db import User,sessions
from learning.classroom_schema import recordings,personal_evidence
from learning.exam_schema import exams
from learning.exams import Paper
from learning.workbook_sync import books
from learning.workbook import checks

ROOT="/api/workspace/continuations"


@pytest.fixture
def setup(accounts,client):
    names,pw=accounts
    def login(n):
        client.post("/api/login", json={"name":names[n],"password":pw}).raise_for_status()
    login(0)
    with sessions.begin() as db:
        owner=db.scalar(select(User.id).where(User.name==names[0]))
        now=datetime.now(timezone.utc)
        audio=str(uuid4())
        db.execute(recordings.insert().values(id=audio,owner=owner,lesson_id=None,size=1,received=1,sha256="0"*64,
            status="transcribed",segments=[{"text":"反射系数为什么有负值","start_ms":2000},
            {"text":"因为反射系数的分子小于零","start_ms":61001}]))
        db.execute(personal_evidence.insert().values(id=str(uuid4()),owner=owner,recording_id=audio,segment=0,kind="student_question"))
        book="book"+uuid4().hex
        db.execute(books.insert().values(owner=owner,id=book,name="微波实验",revision=2,updated=now,
            content=dict(id=book,name="微波实验",at=0,updated=int(now.timestamp()*1000),split=50,
                         pages=[dict(id=uuid4().hex,strokes=[],paper="grid",corrections=[{"wrong":"1","correct":"0","reason":"反射系数符号"}])],
                         sources=[{"recording_id":audio}])))
        for n in range(2):
            db.execute(checks.insert().values(id=str(uuid4()),owner=owner,book=book,created=now,text="课堂更正",model="test",
                sources=[{"recording_id":audio,"revision":"a"}]))
        example = Paper(questions=[
            dict(prompt="特性阻抗 50 Ω，负载 75 Ω，反射电压的符号？",options=["同相","反相"],
                hint="比较负载与特性阻抗",explanation="负载阻抗更大，所以同相。",criteria=[dict(description="选 A",points=3)]),
            dict(prompt="计算反射系数并写出分式",hint="分母取两阻抗之和",explanation="反射系数为 0.2。",
                criteria=[dict(description="正确列式",points=4)]),
        ])
        db.execute(exams.insert().values(id=str(uuid4()),owner=owner,topic="模拟测验",minutes=30,paper=[dict(id=str(uuid4()),**q.model_dump()) for q in example.questions],answers=["",""],
                                          revision=2,started_at=int(time.time()),ends_at=int(time.time())+1800,state="active"))
    return login, owner, audio, book


def rows(client):
    r=client.get(ROOT)
    assert r.status_code==200,r.text
    return r.json()


def test_search_owner_and_time(setup,client):
    login,owner,audio,book=setup
    def search(q):
        r=client.get("/api/workspace/library-search",params={"q":q,"detail":True,"expand":True})
        r.raise_for_status()
        return [m["source"] for m in r.json()["matches"]]
    assert search("分子")[0]==dict(recording_id=audio,segment=1,course_id=None,start_ms=61001)
    assert search("微波")[0]["book_id"]==book
    login(1)
    assert search("分子")==search("微波")==[]


def test_scoped_resume_ignore_and_revision(setup,client):
    login,owner,audio,book=setup
    cards=rows(client)
    assert sorted(c["kind"] for c in cards)==["check","exam","practice","question"]
    assert next(c for c in cards if c["kind"]=="question")["source"]["start_ms"]==61001
    key=next(c for c in cards if c["kind"]=="check")["key"]
    for op in ["later","active","ignored","active","done"]:
        r=client.post(ROOT+"/"+key,json=dict(op=op))
        assert r.status_code==200,r.text
        assert next(c for c in rows(client) if c["kind"]=="check")["status"]==op
    with sessions.begin() as db:
        db.execute(checks.insert().values(id=str(uuid4()),owner=owner,book=book,created=datetime.now(timezone.utc),
          text="修订",sources=[{"recording_id":audio,"revision":"b"}],model="test"))
    assert next(c for c in rows(client) if c["kind"]=="check")["status"]=="active"
    assert client.post(ROOT+"/"+key,json={"op":"active"}).status_code==404
    login(1)
    assert not rows(client)
    assert client.post(ROOT+"/"+cards[0]["key"],json={"op":"active"}).status_code==404


def test_two_answers_before_reveal_same_after_return(setup,client):
    login,owner,audio,book=setup
    key=next(c["key"] for c in rows(client) if c["kind"]=="practice")
    url=ROOT+"/"+key
    q=client.post(url,json={"op":"start"}).json()
    assert len(q["questions"])==2 and all(set(i)=={"prompt","choices"} for i in q["questions"])
    answers=[dict(pick=0,reason="150>75"),dict(pick=2,reason="37.5<75")]
    for bad in (answers[:1],[answers[0],dict(pick=0,reason=" ")],[]):
        assert client.post(url,json={"op":"submit","answers":bad}).status_code==422
    done=client.post(url,json={"op":"submit","answers":answers}).json()
    assert all(c["correct"] for c in done["result"]["answers"])
    assert client.post(url,json={"op":"submit","answers":answers[::-1]}).json()==done
    with sessions.begin() as db:
        b=db.execute(select(books).where(books.c.owner==owner)).mappings().one()
        assert b.revision==2 and b.content["pages"][0]["corrections"][0]["wrong"]=="1"
        db.execute(update(books).where(books.c.owner==owner).values(content=dict(pages=[])))
    assert next(c for c in rows(client) if c["key"]==key)==done
    login(1)
    assert client.post(url,json={"op":"start"}).status_code==404
