"""Real owned indexing, cross-engine retrieval and missing-fact acceptance."""
import json,os,time,uuid
from pathlib import Path
from urllib.parse import urlparse
import httpx

cfg=json.loads(Path(os.environ['ALAN_PARITY_CREDENTIALS']).read_text(encoding='utf8'))
assert urlparse(cfg['origin']).hostname in ('localhost','127.0.0.1')
out=Path(os.getenv('PARITY_OUT','.local/upstream-parity'));out.mkdir(parents=True,exist_ok=True)
token=os.getenv('PARITY_FIXTURE_TOKEN') or uuid.uuid4().hex[:10].upper()
document=Path(os.getenv('PARITY_KNOWLEDGE_FIXTURE','acceptance/upstream-parity/fixtures/reading.md')).read_text(encoding='utf8').replace('7429',token)
assert token in document,'The actual indexed fixture must contain the expected unseen label'
prompt='请从当前选定的实验资料中核对：最终使用的增益、输入4 V时的实际输出、验收标签、下一次校准地点；还需要下一次校准日期和供电电流。资料没有写明的请直说缺少，不要推断。'
report={'case':'J01-alan-owned-knowledge','checks':[],'token':token,'semanticReview':'pending','frontendReview':'pending'}
def checked(response):response.raise_for_status();return response.json()
def check(name,ok):report['checks'].append({'name':name,'passed':bool(ok)});assert ok,name
try:
 with httpx.Client(base_url=cfg['origin'],trust_env=False,headers={'X-Learning-Client':'1'},timeout=60) as c,httpx.Client(base_url=cfg['origin'],trust_env=False,headers={'X-Learning-Client':'1'},timeout=60) as other:
  checked(c.post('/api/login',json=cfg['accounts'][0]));checked(other.post('/api/login',json=cfg['accounts'][1]))
  asset=checked(c.post('/api/files',params={'name':'验收-实验资料.md'},content=document.encode('utf8')))
  kid=str(uuid.uuid4());body={'id':kid,'title':'验收：岚河实验资料','asset_ids':[asset['id']]};collection=checked(c.post('/api/agent/knowledge',json=body));report.update(knowledge=kid,asset=asset['id'])
  check('create_idempotent',checked(c.post('/api/agent/knowledge',json=body))['id']==kid)
  check('foreign_asset_cannot_be_indexed',other.post('/api/agent/knowledge',json={**body,'id':str(uuid.uuid4())}).status_code==404)
  for _ in range(500):
   collection=next(x for x in checked(c.get('/api/agent/knowledge')) if x['id']==kid)
   if collection['state'] in ('ready','failed','outdated'):break
   time.sleep(.5)
  report['collection']=collection;check('actual_native_index_ready',collection['state']=='ready')
  cid=str(uuid.uuid4());checked(c.post('/api/agent/conversations',json={'id':cid,'title':'验收：按资料核对实验'}));report['conversation']=cid
  foreign_cid=str(uuid.uuid4());checked(other.post('/api/agent/conversations',json={'id':foreign_cid,'title':'另一个账号的隔离检查'}))
  check('foreign_knowledge_cannot_be_selected',other.post('/api/agent/conversations/'+foreign_cid+'/turns',json={'id':str(uuid.uuid4()),'text':prompt,'knowledge_ids':[kid]}).status_code==404)
  check('raw_native_name_injection_rejected',c.post('/api/agent/conversations/'+cid+'/turns',json={'id':str(uuid.uuid4()),'text':prompt,'knowledge_bases':['unowned-raw-native-name']}).status_code==422)
  def turn(text,engine):
   run=checked(c.post('/api/agent/conversations/'+cid+'/turns',json={'id':str(uuid.uuid4()),'text':text,'engine':engine,'knowledge_ids':[kid]}))
   for _ in range(1000):
    run=checked(c.get('/api/agent/runs/'+run['id']))
    if run['state'] in ('completed','failed','cancelled','interrupted','waiting_input'):break
    time.sleep(.3)
   check(engine+'_retrieval_turn_completed',run['state']=='completed');d=checked(c.get('/api/agent/conversations/'+cid));report.setdefault('answers',[]).append(d['messages'][-1]);return run['answer']
  answer=turn(prompt,'deeptutor');check('fresh_unseen_marker_in_native_retrieval',token in answer);check('known_conditions_in_reply',all(s in answer for s in ['1.8','6.8','R-17']));check('missing_facts_not_invented',any(x in answer for x in ['没有提供','未提供','未写','没有写','未给出','缺少','没有明确']))
  answer=turn('接着刚才的材料，输入改为2 V时实际输出多少？同时再说一下验收标签，不要改文件或建任务。','qwenpaw');check('other_engine_actual_retrieval_and_correction',token in answer and '3.6' in answer)
  c.delete('/api/files/'+asset['id']).raise_for_status()
  check('deleted_source_disables_stale_index',c.post('/api/agent/conversations/'+cid+'/turns',json={'id':str(uuid.uuid4()),'text':'再读旧资料','knowledge_ids':[kid]}).status_code==409)
  report['status']='execution-passed-review-pending'
except Exception as e:report.update(status='failed',error=str(e));raise
finally:
 (out/'knowledge-fixture.md').write_text(document,encoding='utf8')
 (out/'alan-knowledge.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
 print(json.dumps({k:report.get(k) for k in ('case','status','knowledge','conversation','checks','error')},ensure_ascii=False))
