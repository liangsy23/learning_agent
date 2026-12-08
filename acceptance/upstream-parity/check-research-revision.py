"""Continue a real research conversation: audit, recompute and save a concise revision."""
import hashlib,json,os,time,uuid
from pathlib import Path
from urllib.parse import urlparse
import httpx

out=Path(os.getenv('PARITY_OUT','.local/upstream-parity')).resolve()
cfg=json.loads(Path(os.environ['ALAN_PARITY_CREDENTIALS']).read_text())
assert urlparse(cfg['origin']).hostname in ('localhost','127.0.0.1')
source=Path(os.environ['PARITY_RESEARCH_REFERENCE']).resolve()
assert source.is_relative_to(out)
reference=json.loads(source.read_text());cid=reference['alan']['conversation'];original=reference['alan']['result']
tag=uuid.uuid4().hex[:8];target=f'acceptance/research-revised-{tag}.md'
result={'case':'research-audit-and-revision','tag':tag,'conversation':cid,'reference':source.name,'status':'running','checks':[]}
def checked(r):r.raise_for_status();return r.json()
def check(name,value):result['checks'].append({'name':name,'passed':bool(value)});assert value,name
try:
 with httpx.Client(base_url=cfg['origin'],headers={'X-Learning-Client':'1'},trust_env=False,timeout=30)as c:
  checked(c.post('/api/login',json=cfg['accounts'][0]))
  prompt=(f'请复核刚才研究报告的全文并生成修订后的完整报告，不是操作卡。逐项检查模型假设、推导与数字、条件是否前后一致；'
   '重点检查报告有没有把近似说成严格结论、有没有在相同定义下得到冲突结论。实际用计算工具验证，并自行推导判断，不能仅复制原报告。'
   '外部论据必须有实际原文，取不到就简短标明缺口，不假装验证，也不编造抓取失败的原因。'
   f'修订版请简洁、避免重复，不超过3500个汉字，保留必要公式与可执行步骤；只把修订报告保存到当前工作区的 {target}，'
   '不要覆盖原研究报告或任何其他文件，不创建定时任务。最终回复简短说明实际纠正的主要问题并给出文件。')
  result['prompt']=prompt
  run=checked(c.post('/api/agent/conversations/'+cid+'/turns',json={'id':str(uuid.uuid4()),'text':prompt,'engine':'qwenpaw'}))
  deadline=time.monotonic()+360
  while time.monotonic()<deadline:
   run=checked(c.get('/api/agent/runs/'+run['id']))
   if run['state']in('completed','failed','interrupted','cancelled','waiting_input'):break
   time.sleep(.6)
  result['run']=run
  if run['state']not in('completed','failed','interrupted','cancelled','waiting_input'):
   checked(c.post('/api/agent/runs/'+run['id']+'/cancel',json={'id':str(uuid.uuid4())}))
  events=c.get('/api/agent/runs/'+run['id']+'/events?follow=false');events.raise_for_status()
  (out/f'alan-research-revision-{tag}.ndjson').write_text(events.text,encoding='utf8')
  check('revision_turn_completed',run['state']=='completed')
  rows=[json.loads(line)for line in events.text.splitlines()if line]
  check('original_report_actually_loaded_in_full',any(e['event']=='report_read'and e['data'].get('complete')and e['data'].get('sha256')==reference['alan']['sha256']for e in rows))
  detail=checked(c.get('/api/agent/conversations/'+cid));message=next(m for m in reversed(detail['messages'])if m.get('run_id')==run['id']and m['role']=='assistant');result['message']=message
  files=message['data'].get('files',[]);file=next((f for f in files if f['name']==Path(target).name),None)
  check('revision_is_an_actual_downloadable_file',file is not None)
  response=c.get('/api/files/'+file['id']);response.raise_for_status();body=response.content
  check('revision_hash_matches',hashlib.sha256(body).hexdigest()==file['sha256'])
  before=next(m for m in detail['messages']if m['id']==original['id'])
  check('original_report_immutable',hashlib.sha256(before['text'].encode()).hexdigest()==reference['alan']['sha256'])
  (out/f'alan-research-revision-{tag}.md').write_bytes(body)
  result['status']='execution-passed-semantic-review-pending'
except Exception as e:result.update(status='failed',error=str(e));raise
finally:
 (out/f'alan-research-revision-{tag}.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
 print(json.dumps({k:result.get(k)for k in('tag','status','checks','error')},ensure_ascii=False))
