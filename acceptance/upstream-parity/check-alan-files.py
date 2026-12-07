"""Real QwenPaw writes, immutable 阿蓝 snapshots, and cross-engine correction."""
import json, os, time, uuid, hashlib
from pathlib import Path
from urllib.parse import urlparse
import httpx

cfg=json.loads(Path(os.environ['ALAN_PARITY_CREDENTIALS']).read_text(encoding='utf8'))
assert urlparse(cfg['origin']).hostname in ('127.0.0.1','localhost'), 'Use isolated loopback QA'
out=Path(os.getenv('PARITY_OUT','.local/upstream-parity'));out.mkdir(parents=True,exist_ok=True)
cid=str(uuid.uuid4());target='acceptance/alan-file-'+cid+'.txt'
report={'case':'J03-alan-file-snapshots','conversation':cid,'checks':[],'semanticReview':'pending','frontendReview':'pending'}
def checked(response):response.raise_for_status();return response.json()
def check(name,value):report['checks'].append({'name':name,'passed':bool(value)});assert value,name
try:
 with httpx.Client(base_url=cfg['origin'],headers={'X-Learning-Client':'1'},trust_env=False,timeout=30) as c:
  checked(c.post('/api/login',json=cfg['accounts'][0]));checked(c.post('/api/agent/conversations',json={'id':cid,'title':'验收：生成文件与跨引擎更正'}))
  def turn(text,engine='qwenpaw'):
   run=checked(c.post('/api/agent/conversations/'+cid+'/turns',json={'id':str(uuid.uuid4()),'text':text,'engine':engine}))
   for _ in range(600):
    run=checked(c.get('/api/agent/runs/'+run['id']))
    if run['state'] in ('completed','failed','interrupted','cancelled','waiting_input'):break
    time.sleep(.25)
   check('native_turn_completed_'+str(len(report['checks'])),run['state']=='completed')
   return checked(c.get('/api/agent/conversations/'+cid))['messages'][-1]
  first=turn(f'这是虚构软件验收。增益2.4，输入1.25 V。请用文件工具创建且只创建当前工作区中的 {target}。文件全文只能是增益乘输入的计算结果，保留两位小数，然后一个空格、V和一个换行。不要操作其他文件、联网、委派或创建任务。')
  a=first['data'].get('files',[]);check('real_file_snapshot_exposed',len(a)==1)
  original=c.get('/api/files/'+a[0]['id']);check('first_exact_bytes',original.content==b'3.00 V\n')
  turn('更正：增益改为1.8，输入仍是1.25 V。算出新的输出，只回复结果，不修改文件、不建任务。','deeptutor')
  latest=turn('请把刚才那个文件的计算结果更新为最新更正后的值，格式仍是两位小数、一个空格、V、换行。只修改那个文件，不操作其他文件，不联网、不创建任务。')
  b=latest['data'].get('files',[]);check('new_revision_snapshot_exposed',len(b)==1 and a[0]['id']!=b[0]['id'])
  modified=c.get('/api/files/'+b[0]['id']);check('cross_engine_correction_in_actual_file',modified.content==b'2.25 V\n')
  check('old_snapshot_immutable',c.get('/api/files/'+a[0]['id']).content==original.content)
  check('hash_matches_actual_bytes',b[0]['sha256']==hashlib.sha256(modified.content).hexdigest())
  with httpx.Client(base_url=cfg['origin'],headers={'X-Learning-Client':'1'},trust_env=False,timeout=30) as other:
   checked(other.post('/api/login',json=cfg['accounts'][1]));check('foreign_account_cannot_download',other.get('/api/files/'+b[0]['id']).status_code==404)
  report.update(status='execution-passed-review-pending',files=[a[0],b[0]])
except Exception as e:report.update(status='failed',error=str(e));raise
finally:
 (out/'alan-files.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
 print(json.dumps({k:report.get(k) for k in ('case','status','conversation','checks','error')},ensure_ascii=False))
