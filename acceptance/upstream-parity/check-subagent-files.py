"""Real foreground child writes must appear as immutable owned Alan assets."""
import hashlib
import json
import os
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse
import httpx

cfg=json.loads(Path(os.environ['ALAN_PARITY_CREDENTIALS']).read_text(encoding='utf8'))
assert urlparse(cfg['origin']).hostname in ('127.0.0.1','localhost')
out=Path(os.getenv('PARITY_OUT','.local/upstream-parity'));out.mkdir(parents=True,exist_ok=True)
tag=uuid.uuid4().hex[:8];cid=str(uuid.uuid4());target=f'acceptance/child-file-{tag}.txt'
report={'case':'foreground-child-file-snapshots','tag':tag,'conversation':cid,'target':target,'checks':[],'turns':[],'status':'running'}
def checked(r):r.raise_for_status();return r.json()
def check(name,value):report['checks'].append({'name':name,'passed':bool(value)});assert value,name
try:
 with httpx.Client(base_url=cfg['origin'],headers={'X-Learning-Client':'1'},trust_env=False,timeout=30)as c:
  checked(c.post('/api/login',json=cfg['accounts'][0]));checked(c.post('/api/agent/conversations',json={'id':cid,'title':'子任务文件验收 '+tag}))
  def turn(body):
   prompt=f'这是隔离软件验收。请创建且只创建一名原生子Agent：foreground，即background=false、fork=false、skills=[]、allowed_tools=["write_file"]。把下面完整要求交给它：只用write_file在当前工作区写入 {target}，内容严格为下面一行并带末尾换行，不加解释、不操作其他文件、不再委派。\n{body}\n父Agent等待真实完成，再简短告知结果。父Agent自己不要写文件。'
   run=checked(c.post(f'/api/agent/conversations/{cid}/turns',json={'id':str(uuid.uuid4()),'text':prompt,'engine':'qwenpaw'}))
   deadline=time.monotonic()+180
   while time.monotonic()<deadline:
    run=checked(c.get('/api/agent/runs/'+run['id']))
    if run['state']in('completed','failed','interrupted','cancelled','waiting_input'):break
    time.sleep(.5)
   if run['state']not in('completed','failed','interrupted','cancelled','waiting_input'):
    checked(c.post('/api/agent/runs/'+run['id']+'/cancel',json={'id':str(uuid.uuid4())}))
   detail=checked(c.get('/api/agent/conversations/'+cid));message=next(m for m in reversed(detail['messages'])if m.get('run_id')==run['id']and m['role']=='assistant')
   report['turns'].append({'run':run,'message':message});check('parent_completed_'+str(len(report['turns'])),run['state']=='completed')
   files=message['data'].get('files',[]);check('child_file_exposed_'+str(len(report['turns'])),len(files)==1)
   response=c.get('/api/files/'+files[0]['id']);response.raise_for_status();check('exact_download_'+str(len(report['turns'])),response.content==(body+'\n').encode())
   check('download_hash_'+str(len(report['turns'])),files[0]['sha256']==hashlib.sha256(response.content).hexdigest())
   return files[0],response.content
  first,raw=turn('青岚-'+tag+' G=1.6; output=2.00 V')
  second,_=turn('青岚-'+tag+' G=1.8; output=2.25 V')
  check('new_child_revision_distinct',first['id']!=second['id'])
  check('old_child_snapshot_immutable',c.get('/api/files/'+first['id']).content==raw)
  with httpx.Client(base_url=cfg['origin'],headers={'X-Learning-Client':'1'},trust_env=False,timeout=30)as other:
   checked(other.post('/api/login',json=cfg['accounts'][1]));check('other_account_denied',other.get('/api/files/'+second['id']).status_code==404)
  report['status']='execution-passed-review-pending'
except Exception as e:report.update(status='failed',error=str(e));raise
finally:
 (out/f'alan-child-files-{tag}.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
 print(json.dumps({k:report.get(k)for k in('tag','status','checks','error')},ensure_ascii=False))
