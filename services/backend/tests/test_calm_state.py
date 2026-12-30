import time
from sqlalchemy import select
from learning.db import sessions, User
from learning.advice_schema import preferences

def test_reading_position_is_private_and_checks_file_owner(client, accounts):
    names,pw=accounts
    client.post('/api/login',json={'name':names[0],'password':pw}).raise_for_status()
    asset=client.post('/api/files?name=reading.md',content=b'# Note').json()
    state={'source':{'asset_id':asset['id'],'page':1},'title':'Reading','position':240}
    assert client.put('/api/workspace/reading-state',json=state).status_code==200
    assert client.get('/api/workspace/reading-state').json()['position']==240
    second=client.post('/api/files?name=waves.md',content=b'# Waves').json()
    client.put('/api/workspace/reading-state',json={'source':{'asset_id':second['id'],'page':2}}).raise_for_status()
    state["source"]["page"]=4
    client.put('/api/workspace/reading-state',json=state).raise_for_status()
    history=client.get('/api/workspace/reading-state?history=true').json()['history']
    assert [(row["source"]["asset_id"],row["source"]["page"]) for row in history]==[(asset["id"],4),(second["id"],2)]
    assert "history" not in client.get('/api/workspace/reading-state').json()
    client.post('/api/login',json={'name':names[1],'password':pw}).raise_for_status()
    assert client.get('/api/workspace/reading-state?history=true').json() is None
    assert client.put('/api/workspace/reading-state',json=state).status_code==404

def test_reminder_delivery_quiet_hours_and_late_reconnection():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from learning.advice_api import reminder_status
    from learning.advice_policy import Settings

    p = Settings()
    at = lambda day, hour: int(datetime(2026, 12, day, hour, tzinfo=ZoneInfo(p.timezone)).timestamp())
    for start in (at(12, 23), at(12, 20)):
        goal = {"remind_at": start}
        assert reminder_status(goal, p, at(13, 1)) == {"delivery": "waiting", "notify_at": at(13, 8)}
        assert reminder_status(dict(goal, paused=True), p, at(13, 1))["notify_at"] == 0
        assert reminder_status(dict(goal, android_ack=at(13, 10)), p, at(13, 11))["delivery"] == "posted"
    p.rest_until = at(13, 12)
    assert reminder_status(goal, p, at(12, 18)) == {"delivery": "rest", "notify_at": 0}


def test_millisecond_reminder_does_not_break_other_alarms(client, accounts):
    from learning.advice_api import reminder_status
    from learning.advice_policy import Settings

    names, pw = accounts
    client.post('/api/login', json={'name': names[0], 'password': pw}).raise_for_status()
    now = int(time.time())
    malformed = {'title': '复习', 'remind_at': (now + 30) * 1000}
    assert client.post('/api/advice/goals', json=malformed).status_code == 422
    valid = client.post('/api/advice/goals', json={**malformed, 'remind_at': now + 60}).json()
    assert client.patch('/api/advice/goals/' + valid['id'], json=malformed).status_code == 422
    assert reminder_status(malformed, Settings(), now) == {
        'delivery': 'invalid', 'notify_at': 0, 'remind_at': None}
    assert client.get('/api/advice/goals?for_android=true').json()[0]['remind_at'] == now + 60


def test_reminder_pause_due_delivery_and_account_isolation(client,accounts):
    names,pw=accounts
    client.post('/api/login',json={'name':names[0],'password':pw}).raise_for_status()
    client.put('/api/advice/settings',json={'quiet_from':0,'quiet_to':0}).raise_for_status()
    goal=client.post('/api/advice/goals',json={'title':'Review','remind_at':int(time.time())+120}).json()
    key=goal['id'];path='/api/advice/goals/'+key
    assert client.patch(path,json={'paused':True}).json()['paused']
    assert client.get('/api/advice/reminders/android').json()==[]
    with sessions.begin() as db:
        owner=db.scalar(select(User.id).where(User.name==names[0]))
        settings=dict(db.scalar(select(preferences.c.settings).where(preferences.c.owner==owner)))
        due=int(time.time())-3
        settings['goals'][0]['remind_at']=due
        db.execute(preferences.update().where(preferences.c.owner==owner).values(settings=settings))
    assert client.get('/api/advice/reminders/android').json()==[]
    client.patch(path,json={'paused':False}).raise_for_status()
    [notification]=client.get('/api/advice/reminders/android').json()
    assert notification['id']==key and notification['edition']==due and not notification['acknowledged']
    assert client.post('/api/advice/reminders/'+key+'/ack',json={'edition':due}).status_code==204
    assert client.get('/api/advice/reminders/android').json()[0]['acknowledged']
    assert client.get('/api/advice/goals?for_android=true').json()[0]['delivery']=='posted'
    client.post('/api/login',json={'name':names[1],'password':pw}).raise_for_status()
    assert client.patch(path,json={'paused':True}).status_code==404
    assert client.post('/api/advice/reminders/'+key+'/ack',json={'edition':due}).status_code==404

def test_runtime_reminder_requires_ticket_and_retries_do_not_duplicate(client,accounts):
    from uuid import uuid4
    from datetime import datetime, timezone
    from learning.auth import digest
    from learning.db import Binding
    names,pw=accounts
    when=datetime.fromtimestamp(int(time.time())+600,timezone.utc).isoformat()
    data={'title':'Review notes','when':when}
    assert client.post('/internal/runtime/reminders',json=data).status_code==401
    ticket=uuid4().hex
    with sessions.begin() as db:
        owner=db.scalar(select(User.id).where(User.name==names[0]))
        db.add(Binding(owner=owner,qwenpaw=f'http://test-{owner}',deeptutor=f'http://test-{owner}',tool_digest=digest(ticket)))
    a=client.post('/internal/runtime/reminders',json=data,headers={'Authorization':'Bearer '+ticket})
    a.raise_for_status()
    b=client.post('/internal/runtime/reminders',json=data,headers={'Authorization':'Bearer '+ticket})
    b.raise_for_status()
    assert a.json()['reminder']['id']==b.json()['reminder']['id']
    assert a.json()['subject']==owner


def test_only_use_readable_headings_for_numbered_files():
    from learning.reading_state import cover_label
    assert cover_label("10(7).pdf", "导行电磁波与波导 和分界面改变") == "导行电磁波与波导"
    assert cover_label("9 上.pdf", "TEM波传输线与传输线理论 和上一章") == "TEM波传输线与传输线理论"
    assert cover_label("13221411_信息论与编码理论.第2版_p338.pdf", "教育部") == "信息论与编码理论.第2版"
    assert cover_label("10.pdf", "北京邮电大学") is None
    assert cover_label("课后习题.pdf", "系统传输理论") is None
