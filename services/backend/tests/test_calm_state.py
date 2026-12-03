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
    client.post('/api/login',json={'name':names[1],'password':pw}).raise_for_status()
    assert client.get('/api/workspace/reading-state').json() is None
    assert client.put('/api/workspace/reading-state',json=state).status_code==404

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
        db.add(Binding(owner=owner,qwenpaw='http://test',deeptutor='http://test',tool_digest=digest(ticket)))
    a=client.post('/internal/runtime/reminders',json=data,headers={'Authorization':'Bearer '+ticket})
    a.raise_for_status()
    b=client.post('/internal/runtime/reminders',json=data,headers={'Authorization':'Bearer '+ticket})
    b.raise_for_status()
    assert a.json()['reminder']['id']==b.json()['reminder']['id']
    assert a.json()['subject']==owner
