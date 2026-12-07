"""Continue a real native research report in the other engine, then save a card."""
import hashlib,json,os,time,uuid
from pathlib import Path
from urllib.parse import urlparse
import httpx

out=Path(os.getenv('PARITY_OUT','.local/upstream-parity'))
cfg=json.loads(Path(os.environ['ALAN_PARITY_CREDENTIALS']).read_text(encoding='utf8'))
source=json.loads(Path(os.environ['ALAN_RESEARCH_REPORT']).read_text(encoding='utf8'))
assert urlparse(cfg['origin']).hostname in ('localhost','127.0.0.1')
cid=source['conversation'];report={'case':'J04-report-continuation','checks':[],'semanticReview':'pending','frontendReview':'pending','conversation':cid}
def checked(r):r.raise_for_status();return r.json()
def check(name,ok):report['checks'].append({'name':name,'passed':bool(ok)});assert ok,name
try:
 with httpx.Client(base_url=cfg['origin'],trust_env=False,headers={'X-Learning-Client':'1'},timeout=40) as c:
  checked(c.post('/api/login',json=cfg['accounts'][0]))
  original=next(m for m in checked(c.get('/api/agent/conversations/'+cid))['messages'] if any('research_report' in p for p in m['data'].get('products',[])))
  before=hashlib.sha256(original['text'].encode()).hexdigest()
  def turn(text):
   run=checked(c.post('/api/agent/conversations/'+cid+'/turns',json={'id':str(uuid.uuid4()),'text':text,'engine':'qwenpaw'}))
   for _ in range(800):
    run=checked(c.get('/api/agent/runs/'+run['id']))
    if run['state'] in ('completed','failed','interrupted','cancelled'):break
    time.sleep(.3)
   check('turn_completed_'+str(len(report['checks'])),run['state']=='completed')
   events=c.get('/api/agent/runs/'+run['id']+'/events',params={'follow':'false'});events.raise_for_status()
   values=[json.loads(line)for line in events.text.splitlines() if line.strip()]
   d=checked(c.get('/api/agent/conversations/'+cid));message=next(m for m in d['messages'] if m['run_id']==run['id'] and m['role']=='assistant')
   report.setdefault('turns',[]).append({'run':run,'events':values,'message':message});return run,message,values
  _,message,events=turn('接着刚才那份完整研究报告。请先用 learning_report 工具读取报告全文（有下一页就继续读），再简短说明报告给出的63.2%法和10%—90%上升时间法各怎么求时间常数。先不要保存文件，不修改报告，也不要建立任务。')
  calls=[e for e in events if e.get('event')=='tool' and e.get('data',{}).get('name')=='learning_report' and e.get('data',{}).get('state')=='success']
  check('actual_full_report_read_tool_used',len(calls)>=2)
  check('first_turn_did_not_write_files',not message['data'].get('files'))
  name='RC测量操作卡-'+uuid.uuid4().hex[:8]+'.md'
  _,message,_=turn('现在确认保存一份简洁的操作卡，文件名“'+name+'”。只写这一个Markdown文件，内容包括刚才两种测量法、这个实验的理论时间常数与63.2%对应电压、至少一条实际测量前提；不要覆盖原报告，不创建提醒。写好后给我文件。')
  files=message['data'].get('files',[]);file=next((f for f in files if f['name']==name),None)
  check('actual_card_file_downloadable',file is not None)
  response=c.get('/api/files/'+file['id']);response.raise_for_status();body=response.text;report['saved_card']=body
  check('card_retains_experiment_and_second_method','1' in body and 'ms' in body and '3.16' in body and any(s in body for s in ('2.197','2.2','ln 9','ln(9)','ln9')))
  current=next(m for m in checked(c.get('/api/agent/conversations/'+cid))['messages'] if m['id']==original['id'])
  check('original_report_unchanged',hashlib.sha256(current['text'].encode()).hexdigest()==before)
  report['status']='execution-passed-review-pending'
except Exception as e:report.update(status='failed',error=str(e));raise
finally:
 (out/'alan-report-continuation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
 print(json.dumps({k:report.get(k)for k in ('case','status','checks','error')},ensure_ascii=False))
