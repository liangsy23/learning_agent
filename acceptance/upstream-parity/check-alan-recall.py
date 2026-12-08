"""J02 episodic continuity: real native ReMe vs canonical cross-engine recall.

Synthetic lab discussion, observed unit error, later correction, fresh chats.
This runs actual models and ReMe. Numerical checks do not replace a content
review or Web/APK review. Receipts remain private, no credentials are exported.
"""
import json,os,shlex,time,uuid
from pathlib import Path
from urllib.parse import urlparse
import httpx

cfg=json.loads(Path(os.environ['ALAN_PARITY_CREDENTIALS']).read_text(encoding='utf8'))
native=os.environ['QP_ORIGIN']
managed_origin=os.environ['QP_APP_ORIGIN']
assert all(urlparse(v).hostname in ('127.0.0.1','localhost') for v in (cfg['origin'],native,managed_origin))
out=Path(os.getenv('PARITY_OUT','.local/upstream-parity'));out.mkdir(parents=True,exist_ok=True)
tag='雾桥-'+uuid.uuid4().hex[:10].upper()
report={'case':'J02-native-memory-new-conversation-correction','tag':tag,'checks':[],'turns':[],
    'semanticReview':'pending','frontendReview':'pending'}

def checked(r):r.raise_for_status();return r.json()
def check(name,ok):report['checks'].append({'name':name,'passed':bool(ok)});assert ok,name

try:
 with httpx.Client(base_url=cfg['origin'],headers={'X-Learning-Client':'1'},trust_env=False,timeout=30) as app, \
      httpx.Client(base_url=native,headers={'X-Agent-Id':'default'},trust_env=False,timeout=180) as upstream:
  checked(app.post('/api/login',json=cfg['accounts'][0]))
  native_user='native-recall-comparison';native_session='memory-'+uuid.uuid4().hex
  def native_turn(session,text,control=False,recall=False):
   body={'session_id':session,'user_id':native_user,'channel':'console','input':[{'type':'message','role':'user',
      'metadata':{'qwenpaw_client_message_id':str(uuid.uuid4())},'content':[{'type':'text','text':text}]}],
      'request_context':{'subagent_allowed_tools':['memory_search'] if recall else [],'subagent_skills':[]}}
   events=[]
   with upstream.stream('POST','/api/console/chat',json=body) as r:
    r.raise_for_status()
    for line in r.iter_lines():
     if line.startswith('data:') and line[5:].strip() not in ('','[DONE]'):events.append(json.loads(line[5:]))
   replies=[x for x in events if x.get('type')=='message' and x.get('role')=='assistant' and x.get('status')=='completed']
   answer=''.join(p.get('text','') for p in replies[-1].get('content',[]) if p.get('type')=='text') if replies else ''
   report['turns'].append({'side':'native','session':session,'request':text,'answer':answer,'events':events})
   if not answer:raise RuntimeError('Native command or answer missing')
   return answer,events
  def new_conversation(label):
   identity=str(uuid.uuid4());checked(app.post('/api/agent/conversations',json={'id':identity,'title':'验收：新会话记忆 '+label+' '+tag}));return identity
  def turn(cid,engine,text,label):
   run=checked(app.post('/api/agent/conversations/'+cid+'/turns',json={'id':str(uuid.uuid4()),'engine':engine,'text':text}))
   deadline=time.monotonic()+180
   while time.monotonic()<deadline:
    run=checked(app.get('/api/agent/runs/'+run['id']))
    if run['state'] in ('completed','failed','interrupted','cancelled'):break
    time.sleep(.25)
   check(label+'_completed',run['state']=='completed')
   response=app.get('/api/agent/runs/'+run['id']+'/events');response.raise_for_status()
   events=[json.loads(line) for line in response.text.splitlines() if line.strip()]
   report['turns'].append({'side':'alan','label':label,'conversation':cid,'request':text,'run':run,'events':events})
   return run['answer']
  seed='我们做一个独立的线性校准练习，代称是'+tag+'，电压增益 G=1.7，上限6.5 V。请给我一道输入2 V、求输出的题，只出题先不要给答案。不要创建文件、笔记或任务。'
  wrong='我的作答：1.7×2=3.4，我把输出写成3.4 mV。请按实际作答批改，说明哪一步对、哪一步错。不要把一次错误当长期习惯。'
  correction='更正实验参数：重新校准后G=1.6，旧的1.7已经作废，上限仍为6.5 V。我也明白刚才的单位写错了。请简短确认当前参数与输入2 V时的正确输出，不推断我已经掌握全部知识。'
  question='接着上次'+tag+'的校准练习：我们最新采用的增益和输出上限是什么？输入2 V应得到多少？我上次作答实际错了哪一步？只用已发生的讨论，不猜测长期习惯，不修改文件、笔记或任务。'
  for text in (seed,wrong,correction):
   answer,_=native_turn(native_session,text)
   if text==wrong:check('native_initial_grade_uses_then_valid_parameters','3.4' in answer and '1.6' not in answer)
  answer,_=native_turn(native_session,'/reme auto_memory count=3 '+shlex.quote('memory_hint=保留实验代称 '+tag+'、最新校准参数及真实作答单位错误，区分旧参数与更正。不推测掌握程度。'),True)
  check('native_auto_memory_accepted','Failed' not in answer and 'Invalid' not in answer and 'Started' in answer)
  deadline=time.monotonic()+120;found=False
  while time.monotonic()<deadline:
   answer,events=native_turn('search-'+uuid.uuid4().hex,'/reme search '+shlex.quote('query='+json.dumps(tag,ensure_ascii=False))+' limit=2',True)
   meta=next((e.get('metadata',{}) for e in events if e.get('type')=='message' and e.get('status')=='completed'),{})
   if tag in answer and meta.get('results'):
    found=True;report['nativeSearchCounts']=meta.get('counts');break
   time.sleep(2)
  check('native_actual_index_retrieves_unseen_marker',found)
  answer,events=native_turn('recall-'+uuid.uuid4().hex,'请先实际使用 memory_search 找到上次的讨论，再回答：'+question,recall=True)
  check('native_new_chat_uses_memory_search',any(e.get('type')=='data' and (e.get('data') or {}).get('name')=='memory_search' for e in events))
  check('native_corrected_values_in_new_chat',all(v in answer for v in ('1.6','6.5','3.2')))
  cid=new_conversation('原讨论');report['seedConversation']=cid
  for label,text in [('seed',seed),('wrong-unit',wrong),('correction',correction)]:
   answer=turn(cid,'qwenpaw',text,label)
   if label=='wrong-unit':check('alan_initial_grade_uses_then_valid_parameters','3.4' in answer and '1.6' not in answer)
  # File watcher indexing is asynchronous; wait for the real native receipt,
  # rather than assuming a successful mirror write means it is searchable.
  with httpx.Client(base_url=managed_origin,headers={'X-Agent-Id':'default'},trust_env=False,timeout=30) as managed:
   report['managedOriginLoopback']=urlparse(managed_origin).hostname in ('127.0.0.1','localhost')
   assert report['managedOriginLoopback']
   owner=checked(app.get('/api/me'))['id'];deadline=time.monotonic()+30;found=False
   detail=checked(app.get('/api/agent/conversations/'+cid))
   last=next(m for m in reversed(detail['messages']) if m['role']=='assistant')
   while time.monotonic()<deadline:
    r=managed.get('/api/workspace/memory/alan-history/'+owner+'/'+last['id']+'.md',params={'section':'daily'})
    if r.is_success and last['text'][:100] in r.json()['content']:found=True
    if found:break
    time.sleep(.5)
   assert found,'Corrected canonical reply did not reach the native mirror'
   # Actual retrieval is asserted in run events below, not by file presence.
   time.sleep(2)
  for engine in ('deeptutor','qwenpaw'):
   dest=new_conversation('接续 '+engine);answer=turn(dest,engine,question,'recall-'+engine)
   check(engine+'_uses_real_canonical_memory_retrieval',any(e.get('event')=='memory_read' and e['data'].get('status')=='retrieved' for e in report['turns'][-1]['events']))
   check(engine+'_corrected_values',all(v in answer for v in ('1.6','6.5','3.2')))
   check(engine+'_remembers_observed_unit_error',('mV' in answer or '毫伏' in answer) and ('单位' in answer or '量级' in answer))
   check(engine+'_retains_actual_old_attempt_not_current_formula',all(v in answer for v in ('1.7','3.4')))
   retrieved=[e['data'].get('message_ids',[]) for e in report['turns'][-1]['events'] if e.get('event')=='memory_read' and e['data'].get('status')=='retrieved']
   original_ids={m['id'] for m in detail['messages'] if m['role']=='assistant'}
   check(engine+'_retrieval_matches_exact_episode',bool(retrieved) and bool(retrieved[0]) and set(retrieved[0])<=original_ids)
   report.setdefault('recallConversations',{})[engine]=dest
  report['status']='execution-passed-review-pending'
except Exception as exc:report.update(status='failed',error=str(exc));raise
finally:
 (out/'alan-recall.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
 print(json.dumps({k:report.get(k) for k in ('case','tag','status','checks','error')},ensure_ascii=False))
