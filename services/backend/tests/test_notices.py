from datetime import date,datetime,UTC,timedelta
from uuid import uuid4

from sqlalchemy import select

from learning import classroom_notices as n,continuations as q
from learning.classroom_schema import personal_evidence,recordings
from learning.db import User,sessions
from learning.workbook_sync import books


def transcript(*texts):
    return [{"start_ms":2000+i*10000,"end_ms":7000+i*10000,"text":text} for i,text in enumerate(texts)]


def test_dates_are_not_deadline_guesses():
    day=date(2026,12,25)
    items,failed=n.collect(transcript("1月4日的10:40~12:40要携带证件。","考试就在一月四号，作业已经发布。",
        "作业的提交时间也是一月四号。","一定要在1月4号之前交作业。","去年一月五号考试。","二月十号不用交作业。",
        "明天有没有课？","1月7号考试吗？","假设1月9号交作业","12月24号考试","1月一号不考。"),day)
    exam,homework=items
    assert not failed and exam["kind"]=="exam" and homework["kind"]=="homework"
    assert exam["day"]==homework["day"]=="2027-01-04"
    assert exam["clock"]=="10:40~12:40" and "clock" not in homework
    assert [a["early"] for a in homework["anchors"]]==[False,True]


def test_short_recheck_never_rewrites_transcript(tmp_path,monkeypatch):
    items=transcript("作业的提交时间。","所以在1月4日之前交作业。")
    words=[dict(text=s,start_time=t) for s,t in zip(
        ["作业提交时间也是","一月四号","所以","1","月","4","日","之前"],[110,7500,9000,12400,12900,13100,13200,13300])]
    file=tmp_path/"a.wav"
    file.touch()
    monkeypatch.setattr(n,"recover",lambda *args:[{"words":words}])
    cards,_=n.collect(items,date(2026,12,31),file)
    assert [a["start_ms"] for a in cards[0]["anchors"]]==[7500,12400]
    assert items[0]["text"]=="作业的提交时间。"
    def fail(*args):
        raise ValueError("network")
    monkeypatch.setattr(n,"recover",fail)
    cards,failed=n.collect(items,date(2026,12,31),file)
    assert failed and len(cards[0]["anchors"])==1 and not cards[0]["anchors"][0]["reheard"]


def test_background_discovery_end_of_term_and_dormant_question(accounts,client,tmp_path):
    users,pw=accounts
    def login(i):
        client.post("/api/login",json={"name":users[i],"password":pw}).raise_for_status()
    login(0)
    start=datetime(2026,12,25,1,tzinfo=UTC)
    client.post("/api/classroom/schedule",json={"term":"秋季","course":"物理","weeks":1,
        "starts":start.isoformat(),"ends":(start+timedelta(hours=1)).isoformat(),"chapter":"反射系数"}).raise_for_status()
    lesson=client.get("/api/classroom/lessons").json()[0]
    rid=str(uuid4())
    book="b"+uuid4().hex
    with sessions.begin() as db:
        owner=db.scalar(select(User.id).where(User.name==users[0]))
        db.execute(recordings.insert().values(id=rid,owner=owner,lesson_id=lesson["id"],size=4,received=4,
            sha256="0"*64,status="ready",segments=transcript("一月四号考试。","作业一月四号之前交。","反射系数怎么取？")))
        db.execute(personal_evidence.insert().values(id=str(uuid4()),owner=owner,recording_id=rid,segment=2,kind="student_question"))
        db.execute(books.insert().values(id=book,owner=owner,revision=1,updated=start,name="反射系数练习",
            content=dict(sources=[dict(recording_id=rid,segment=2)],courseId=lesson["course_id"])))
        n.replay(db,owner,0)
        n.replay(db,owner,0)
    assert n.work_once(tmp_path,owner) and not n.work_once(tmp_path,owner)
    with sessions() as db:
        before=list(n.notices(db,owner,date(2027,1,3)))
        assert len(before)==2 and not any(x["archive"] for x in before)
        after={x["action"]:x["archive"] for x in n.notices(db,owner,date(2027,1,5))}
        assert after=={"exam":"passed","homework":""}
        assert {x["archive"] for x in n.notices(db,owner,date(2027,1,7))}=={"passed","unconfirmed"}
    path="/api/workspace/continuations"
    def rows():
        return client.get(path).raise_for_status().json()
    def question():
        return next(c for c in rows() if c["kind"]=="question")
    def opened():
        return client.post(path+"/book/opened",json=dict(id=book)).raise_for_status().json()["found"]
    assert question()["mark"]["segment"]==2
    assert opened() and question()["status"]=="active"
    client.post(path+"/"+question()["key"],json={"op":"done"}).raise_for_status()
    assert opened() and question()["status"]=="done"
    hw=next(c for c in rows() if c.get("action")=="homework")
    client.post(path+"/"+hw["key"],json={"op":"done"}).raise_for_status()
    assert {c["action"]:c["status"]=="done" for c in rows() if c["kind"]=="notice"}=={"exam":False,"homework":True}
    login(1)
    assert not opened() and not rows()
