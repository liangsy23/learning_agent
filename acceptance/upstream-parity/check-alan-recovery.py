"""Actual cancellation and worker recovery; never target production services."""
import json,os,time,uuid,subprocess
from pathlib import Path
from urllib.parse import urlparse
import httpx

cfg=json.loads(Path(os.environ['ALAN_PARITY_CREDENTIALS']).read_text(encoding='utf8'))
native_origin=os.environ['QP_ORIGIN'];container=os.environ['ALAN_QA_WORKER_CONTAINER']
assert all(urlparse(x).hostname in ('127.0.0.1','localhost') for x in (cfg['origin'],native_origin))
week_lab = (container == 'alan-week-sj-worker-1' and urlparse(cfg['origin']).port == 18012
            and urlparse(native_origin).port == 18903)
assert week_lab or (container.startswith('alan-parity-app-') and container.endswith('agent-worker-1'))
out=Path(os.getenv('PARITY_OUT','.local/upstream-parity'));out.mkdir(parents=True,exist_ok=True)
report={'case':'agent-native-cancel-recovery','checks':[],'semanticReview':'pending','frontendReview':'pending'}
def checked(response):response.raise_for_status();return response.json()
def check(name,ok):report['checks'].append({'name':name,'passed':bool(ok)});assert ok,name
def process_snapshot(marker):
 native_container=os.environ.get('ALAN_QA_NATIVE_CONTAINER')
 if not native_container:return None
 assert (week_lab and native_container == 'alan-sj-b3-qwenpaw') or (
     not week_lab and native_container.startswith('alan-parity-app-') and native_container.endswith('qwenpaw-1'))
 code='''import psutil,os,json
needle=%s
seen={}
for p in psutil.process_iter(['pid','ppid','name','cmdline']):
 try:
  if p.pid!=os.getpid() and needle in ' '.join(p.info['cmdline'] or []):
   for q in [p]+p.children(recursive=True):seen[q.pid]={'pid':q.pid,'ppid':q.ppid(),'pgid':os.getpgid(q.pid),'name':q.name()}
 except (psutil.Error,ProcessLookupError):pass
print(json.dumps(list(seen.values())))
'''%repr(marker)
 value=subprocess.run([os.environ.get('PARITY_DOCKER','docker'),'exec',native_container,'python','-c',code],capture_output=True,timeout=15,text=True,encoding='utf8')
 if value.returncode:raise RuntimeError('Native process observer failed')
 return json.loads(value.stdout)
try:
 with httpx.Client(base_url=cfg['origin'],trust_env=False,timeout=30,headers={'X-Learning-Client':'1'}) as c,httpx.Client(base_url=native_origin,trust_env=False,timeout=30) as n:
  for _ in range(150):
   try:
    if n.get('/api/plugins').is_success:break
   except httpx.HTTPError:pass
   time.sleep(.2)
  checked(c.post('/api/login',json=cfg['accounts'][0]))
  def start(title,text):
   cid=str(uuid.uuid4());checked(c.post('/api/agent/conversations',json={'id':cid,'title':title}));run=checked(c.post('/api/agent/conversations/'+cid+'/turns',json={'id':str(uuid.uuid4()),'text':text,'engine':'qwenpaw'}));return cid,run
  def tool_started(run,name):
   for _ in range(240):
    response=c.get('/api/agent/runs/'+run['id']+'/events');response.raise_for_status()
    events=[json.loads(line) for line in response.text.splitlines() if line]
    if any(e.get('event')=='tool' and e.get('data',{}).get('name')==name for e in events):return True
    current=checked(c.get('/api/agent/runs/'+run['id']))
    if current['state'] in ('completed','failed','cancelled','interrupted'):return False
    time.sleep(.1)
   return False
  def done(run):
   for _ in range(600):
    value=checked(c.get('/api/agent/runs/'+run['id']))
    if value['state'] in ('completed','failed','cancelled','interrupted'):return value
    time.sleep(.2)
   raise TimeoutError('Run did not reach a durable terminal state')
  target='acceptance/cancel-'+str(uuid.uuid4())+'.txt'
  marker=target+'.started'
  cid,run=start('验收：停止实际原生工具',f'这是虚构软件验收，只操作当前工作区。请调用 execute_shell_command 前台运行一次 Python：确保acceptance目录存在，在同一个Python进程里立即向 {marker} 写入 started，然后 sleep 30 秒，最后向 {target} 写入 cancelled-test。命令超时设置至少45秒，不后台运行。只操作这两个验收文件，不操作其他文件、联网、委派或创建定时任务。')
  report.update(cancel_run=run['id'],cancel_conversation=cid,cancel_target=target)
  check('real_shell_tool_started_before_cancel',tool_started(run,'execute_shell_command'))
  for _ in range(250):
   if n.get('/api/workspace/file-download',params={'root':'workspace','path':marker}).status_code==200:break
   time.sleep(.1)
  check('actual_delayed_process_reached_marker_before_cancel',n.get('/api/workspace/file-download',params={'root':'workspace','path':marker}).text=='started')
  report['processes_before_cancel']=process_snapshot(marker)
  command={'id':str(uuid.uuid4())};ack=checked(c.post('/api/agent/runs/'+run['id']+'/cancel',json=command));again=checked(c.post('/api/agent/runs/'+run['id']+'/cancel',json=command));check('same_cancel_command_idempotent',ack==again)
  stopped=done(run);check('native_cancellation_confirmed',stopped['state']=='cancelled')
  report['processes_after_cancel']=process_snapshot(marker)
  # Native process-group cancellation must prevent the delayed write too.
  time.sleep(31)
  check('cancelled_tool_left_no_delayed_file',n.get('/api/workspace/file-download',params={'root':'workspace','path':target}).status_code==404)
  target='acceptance/recovery-'+str(uuid.uuid4())+'.txt'
  cid,run=start('验收：断开执行桥后接续',f'这是虚构软件验收。先用 write_file 在当前工作区的 {target} 写入 exactly-once，全文且只有这12个ASCII字符，不添加空格或换行。然后调用 execute_shell_command 前台 sleep 12秒，超时至少30秒。结束后简短确认。不要操作其他文件、联网、委派或创建任务。')
  check('native_recovery_work_admitted',tool_started(run,'execute_shell_command'))
  restarted=subprocess.run([os.environ.get('PARITY_DOCKER','docker'),'restart',container],capture_output=True,timeout=45)
  check('isolated_bridge_restart',restarted.returncode==0)
  completed=done(run);check('same_run_recovered_without_resubmit',completed['state']=='completed')
  d=checked(c.get('/api/agent/conversations/'+cid));report['recovery_conversation']=cid
  files=d['messages'][-1]['data'].get('files',[]);check('recovered_output_downloadable',len(files)==1 and c.get('/api/files/'+files[0]['id']).text=='exactly-once')
  uid=checked(c.get('/api/me'))['id']
  chats=checked(n.get('/api/chats',params={'user_id':uid}));chat=next(x for x in chats if x['session_id']=='alan-'+cid);detail=checked(n.get('/api/chats/'+chat['id']))
  writes=[p['data'] for m in detail['messages'] if m.get('type')=='plugin_call' for p in m.get('content',[]) if p.get('data',{}).get('name')=='write_file']
  check('native_write_executed_only_once',len(writes)==1)
  report['status']='execution-passed-review-pending'
except Exception as e:report.update(status='failed',error=str(e));raise
finally:
 (out/'alan-recovery.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(report,ensure_ascii=False))
