"""Saved profile -> new conversations in both engines -> clear -> stale native file.

Uses only an explicitly prepared loopback QA account. The old three profile
fields are read first and restored in finally; raw receipts stay private.
This checks editable profile continuity, not all native episodic memory.
"""
import json,os,time,uuid
from pathlib import Path
from urllib.parse import urlparse
import httpx

cfg=json.loads(Path(os.environ['ALAN_PARITY_CREDENTIALS']).read_text(encoding='utf8'))
native=os.environ['QP_ORIGIN']
assert all(urlparse(v).hostname in ('127.0.0.1','localhost') for v in (cfg['origin'],native))
out=Path(os.getenv('PARITY_OUT','.local/upstream-parity'));out.mkdir(parents=True,exist_ok=True)
token='青松-'+uuid.uuid4().hex[:10].upper()
report={'case':'saved-profile-cross-engine-and-clearing','token':token,'checks':[],'turns':[]}
def checked(r):r.raise_for_status();return r.json()
def check(name,ok):
    report['checks'].append({'name':name,'passed':bool(ok)})
    assert ok,name

try:
 with httpx.Client(base_url=cfg['origin'],headers={'X-Learning-Client':'1'},trust_env=False,timeout=30) as app,httpx.Client(base_url=native,headers={'X-Agent-Id':'default'},trust_env=False,timeout=30) as upstream:
    checked(app.post('/api/login',json=cfg['accounts'][0]))
    before=checked(app.get('/api/assistant/memory'))
    original={k:before[k] for k in ('style','rhythm','notes')}
    assert all(len(original[k])<=limit for k,limit in [('style',500),('rhythm',400),('notes',500)]),'Original legacy profile needs a lossless restore path before this test'
    try:
        profile={'style':'先给结论，再解释必要推导。','rhythm':'','notes':'软件验收用的个人记号：RC时间常数关系τ=RC，使用代称“'+token+'”。不是真实用户习惯。'}
        saved=checked(app.put('/api/assistant/memory',json=profile));check('real_profile_synced_to_native',saved['synced'])
        def turn(engine,label):
            cid=str(uuid.uuid4());checked(app.post('/api/agent/conversations',json={'id':cid,'title':'验收：个人档案 '+label+' '+engine}))
            run=checked(app.post('/api/agent/conversations/'+cid+'/turns',json={'id':str(uuid.uuid4()),'engine':engine,'text':'我当前个人记忆中为RC时间常数关系保存的个人代称是什么？知道就简短回答代称和关系；不知道就说不知道，不猜测，不修改记忆、文件或任务。'}))
            for _ in range(500):
                run=checked(app.get('/api/agent/runs/'+run['id']))
                if run['state'] in ('completed','failed','interrupted','cancelled'):break
                time.sleep(.2)
            check(label+'_'+engine+'_completed',run['state']=='completed');report['turns'].append({'conversation':cid,'run':run});return run['answer']
        for engine in ('qwenpaw','deeptutor'):
            check(engine+'_new_conversation_reads_saved_profile',token in turn(engine,'saved'))
        checked(app.put('/api/assistant/memory',json={'style':'','rhythm':'','notes':''}))
        # Simulate a lagging native replica with the known test profile only.
        checked(upstream.put('/api/workspace/memory/learning-preferences.md',params={'section':'digest'},json={'content':saved['text']}))
        current=checked(app.get('/api/assistant/memory'))
        check('stale_native_file_does_not_restore_cleared_profile',all(current[k]=='' for k in original) and not current['synced'])
        for engine in ('qwenpaw','deeptutor'):
            answer=turn(engine,'cleared')
            check(engine+'_does_not_resurrect_deleted_alias',token not in answer and any(s in answer for s in ('不知道','没有','未保存','已清空','无法确认','不清楚')))
        with httpx.Client(base_url=cfg['origin'],headers={'X-Learning-Client':'1'},trust_env=False,timeout=30) as other:
            checked(other.post('/api/login',json=cfg['accounts'][1]));other_profile=checked(other.get('/api/assistant/memory'))
            check('other_account_cannot_read_profile',token not in other_profile['text'])
        report['status']='execution-passed-review-pending'
    finally:
        checked(app.put('/api/assistant/memory',json=original));report['original_profile_restored']=True
except Exception as exc:report.update(status='failed',error=str(exc));raise
finally:
 (out/'alan-memory.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
 print(json.dumps({k:report.get(k) for k in ('case','status','checks','original_profile_restored','error')},ensure_ascii=False))
