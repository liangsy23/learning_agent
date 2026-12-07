"""Real full source loading in an existing, long, cross-engine conversation."""
import hashlib,json,os,time,uuid
from pathlib import Path
from urllib.parse import urlparse
import httpx
out=Path(os.getenv('PARITY_OUT','.local/upstream-parity'))
cfg=json.loads(Path(os.environ['ALAN_PARITY_CREDENTIALS']).read_text(encoding='utf8'))
source=json.loads(Path(os.environ['ALAN_RESEARCH_REPORT']).read_text(encoding='utf8'))
assert urlparse(cfg['origin']).hostname in ('localhost','127.0.0.1')
report={'case':'J04-full-report-source-reading','checks':[],'semanticReview':'pending','frontendReview':'pending'}
def checked(r):r.raise_for_status();return r.json()
def check(name,ok):report['checks'].append({'name':name,'passed':bool(ok)});assert ok,name
try:
 with httpx.Client(base_url=cfg['origin'],trust_env=False,headers={'X-Learning-Client':'1'},timeout=40) as c:
  checked(c.post('/api/login',json=cfg['accounts'][0]));cid=source['conversation'];report['conversation']=cid
  d=checked(c.get('/api/agent/conversations/'+cid));original=next(m for m in d['messages'] if any('research_report' in p for p in m['data'].get('products',[])))
  before=hashlib.sha256(original['text'].encode()).hexdigest()
  run=checked(c.post('/api/agent/conversations/'+cid+'/turns',json={'id':str(uuid.uuid4()),'text':'请完整阅读这份研究报告。报告最后一节给出的后续工作优先级具体是什么？按顺序简短列出，保留关键操作。只读取和回答，不保存文件、不修改报告、不创建任务。','engine':'qwenpaw'}))
  for _ in range(600):
   run=checked(c.get('/api/agent/runs/'+run['id']))
   if run['state'] in ('completed','failed','cancelled','interrupted'):break
   time.sleep(.3)
  check('actual_native_answer_completed',run['state']=='completed');report['run']=run
  events=[json.loads(s) for s in c.get('/api/agent/runs/'+run['id']+'/events').text.splitlines() if s]
  receipts=[e['data']for e in events if e.get('event')=='report_read'];report['source_receipts']=receipts
  check('actual_full_report_hash_and_identity',any(r['message_id']==original['id'] and r['sha256']==before and r['complete'] is True for r in receipts))
  check('tail_priority_survives_long_conversation',all(s in run['answer'] for s in ('探头','标定')) and any(s in run['answer'] for s in ('双路径','两条路径','两种方法','交叉')))
  d=checked(c.get('/api/agent/conversations/'+cid));latest=next(m for m in d['messages']if m['role']=='assistant' and m['run_id']==run['id']);check('read_only_request_created_no_file',not latest['data'].get('files'))
  after=next(m for m in d['messages']if m['id']==original['id']);check('original_report_unchanged',hashlib.sha256(after['text'].encode()).hexdigest()==before)
  report['status']='execution-passed-review-pending'
except Exception as e:report.update(status='failed',error=str(e));raise
finally:
 (out/'alan-report-reading.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps({k:report.get(k)for k in ('case','status','checks','error')},ensure_ascii=False))
