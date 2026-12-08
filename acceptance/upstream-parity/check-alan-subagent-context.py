"""Real native child reads the owned canonical root through the learning tool."""
import json,httpx,time,uuid,os,re
from urllib.parse import urlparse
from pathlib import Path
p=Path(os.getenv('PARITY_OUT','.local/upstream-parity'));p.mkdir(parents=True,exist_ok=True);cfg=json.loads(Path(os.environ['ALAN_PARITY_CREDENTIALS']).read_text(encoding='utf8'));native_origin=os.getenv('QP_APP_ORIGIN','http://127.0.0.1:18889');assert all(urlparse(v).hostname in ('127.0.0.1','localhost')for v in (cfg['origin'],native_origin));tag=uuid.uuid4().hex[:8];cid=str(uuid.uuid4());token='岩雀-'+tag;phase='after-fix';r={'case':'native-subagent-root-context','tag':tag,'phase':phase,'conversation':cid,'token':token,'turns':[],'status':'running'}
def save():(p/f'alan-subagent-context-{phase}-{tag}.json').write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding='utf8')
save()
with httpx.Client(base_url=cfg['origin'],headers={'X-Learning-Client':'1'},trust_env=False,timeout=30)as c:
 c.post('/api/login',json=cfg['accounts'][0]).raise_for_status();c.post('/api/agent/conversations',json={'id':cid,'title':'委派上下文验收 '+tag}).raise_for_status()
 def turn(text):
  run=c.post('/api/agent/conversations/'+cid+'/turns',json={'id':str(uuid.uuid4()),'engine':'qwenpaw','text':text}).raise_for_status().json()
  for _ in range(600):
   run=c.get('/api/agent/runs/'+run['id']).raise_for_status().json()
   if run['state']in('completed','failed','cancelled','interrupted','waiting_input'):break
   time.sleep(.5)
  events=c.get('/api/agent/runs/'+run['id']+'/events',params={'follow':'false'}).raise_for_status().text
  es=[json.loads(l)for l in events.splitlines()];d=c.get('/api/agent/conversations/'+cid).raise_for_status().json();m=next((m for m in reversed(d['messages'])if m['run_id']==run['id']and m['role']=='assistant'),None)
  r['turns'].append({'run':run,'message':m,'events':es});save();assert run['state']=='completed',run['state'];return es
 try:
  turn(f'这是虚构的软件验收讨论，专用标记为{token}。有效增益原记1.9，现已更正为1.7；输出上限6.4 V。请只确认这些当前条件，不读写文件、不创建任务、不委派。')
  es=turn('现在实际委派一名原生子Agent，用前台等待它完成。子任务只允许learning_conversation工具，skills为空。让它通过该工具读取本次根会话，返回实验标记、原增益和当前增益、输出上限，并按当前参数计算输入3.75 V时的输出。子任务没有你的历史。不要在委派文字中抄入标记、参数或答案，不自己代答，不保存或联网。')
  outputs=[e['data']['output']for e in es if e.get('event')=='tool'and e.get('data',{}).get('name')=='spawn_subagent'and e['data'].get('state')=='success']
  assert outputs,'No real spawn receipt';child=re.findall(r'\[SESSION: ([^\]]+)\]',outputs[-1])[-1]
  with httpx.Client(base_url=native_origin,headers={'X-Agent-Id':'default'},trust_env=False,timeout=20)as native:
   rows=native.get('/api/chats').raise_for_status().json();row=next(v for v in rows if v['session_id']==child);detail=native.get('/api/chats/'+row['id']).raise_for_status().json();r['child']={'row':row,'detail':detail,'spawnOutput':outputs[-1]}
  calls=[b.get('data')or{}for m in detail['messages']if m.get('type')=='plugin_call_output'for b in m.get('content',[])];actual=[v for v in calls if v.get('name')=='learning_conversation'and v.get('state')=='success'];assert len(actual)==1 and token in actual[0].get('output',''),'Child did not actually load its owned root';assert '6.375'in outputs[-1]and token in outputs[-1],'Child result did not retain actual current conditions';assert row.get('source')=='subagent'and row.get('root_session_id')==row.get('parent_session_id')=='alan-'+cid;assert not r['turns'][-1]['message']['data'].get('files');r['status']='execution-passed-review-pending';save();print(json.dumps({'tag':tag,'phase':phase,'child':child,'childUser':row['user_id'],'root':row.get('root_session_id'),'spawnOutput':outputs[-1][:1200]},ensure_ascii=False))
 except Exception as e:r['status']='failed';r['error']=str(e);save();raise
