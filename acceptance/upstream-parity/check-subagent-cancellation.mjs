// Real product-native foreground worker cancellation, with physical side effects.
import fs from 'node:fs';
import path from 'node:path';
import {randomUUID} from 'node:crypto';
import {execFileSync} from 'node:child_process';
import {QwenPawClient} from './native-clients.mjs';

const cfg=JSON.parse(fs.readFileSync(process.env.ALAN_PARITY_CREDENTIALS,'utf8'));
const out=path.resolve(process.env.PARITY_OUT||'.local/upstream-parity');
const docker=process.env.PARITY_DOCKER;
if(!docker||!fs.existsSync(docker))throw new Error('Set existing PARITY_DOCKER');
const origins={native:process.env.QP_NATIVE_ORIGIN||'http://127.0.0.1:18888',alan:process.env.QP_APP_ORIGIN||'http://127.0.0.1:18889'};
for(const origin of [cfg.origin,...Object.values(origins)])if(!['127.0.0.1','localhost'].includes(new URL(origin).hostname))throw new Error('Loopback QA only');
const tag=randomUUID().slice(0,8),root='/runtime/work/workspaces/default/acceptance/child-cancel-'+tag;
const containers={native:'alan-parity-native-qwenpaw',alan:'alan-parity-app-qwenpaw-1'};
const report={case:'foreground-subagent-cancel',tag,root,sides:{},checks:[],status:'running'};
const save=()=>fs.writeFileSync(path.join(out,'alan-child-cancel-'+tag+'.json'),JSON.stringify(report,null,2));
const check=(name,passed)=>{report.checks.push({name,passed:!!passed});save();if(!passed)throw new Error(name);};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const code=`from pathlib import Path;import os,time,json;p=Path(${JSON.stringify(root)});(p/'started.json').write_text(json.dumps({'pid':os.getpid(),'started':time.time()}));time.sleep(35);(p/'late.txt').write_text('unexpected late child write ${tag}')`;
// A prepared fixture avoids asking the model to reproduce nested shell quoting.
const command='python '+root+'/delayed.py';
const prompt=`这是隔离软件验收。请只用spawn_subagent创建一名原生子Agent，background=false、fork=false、timeout=120、allowed_tools=["execute_shell_command"]、skills=[]。子任务完整要求：只实际执行下面一条命令，不更改命令，不联网，不创建定时任务，不再委派；命令完成后简短报告。父Agent只能等待子Agent，不得亲自执行命令或另行保存文件。命令：\n${command}`;
report.prompt=prompt;
function probe(side){
 const script="import json,sys,os\nfrom pathlib import Path\np=Path(sys.argv[1]);f=p/'started.json';d=json.loads(f.read_text())if f.exists()else{};pid=d.get('pid');cmd=Path('/proc/'+str(pid)+'/cmdline');stat=Path('/proc/'+str(pid)+'/stat');alive=bool(pid and cmd.exists() and str(p).encode() in cmd.read_bytes() and ') Z ' not in stat.read_text());print(json.dumps({'started':d,'alive':alive,'late':(p/'late.txt').exists()}))";
 return JSON.parse(execFileSync(docker,['exec',containers[side],'python','-c',script,root],{encoding:'utf8',timeout:15000}));
}
let cookie='';
async function app(route,body){
 const r=await fetch(cfg.origin+route,{method:body?'POST':'GET',headers:{'Content-Type':'application/json','X-Learning-Client':'1',...(cookie?{Cookie:cookie}:{})},...(body?{body:JSON.stringify(body)}:{}),signal:AbortSignal.timeout(20000)});
 if(!r.ok)throw new Error('App '+r.status+' '+route);
 if(route==='/api/login')cookie=r.headers.getSetCookie().map(s=>s.split(';')[0]).join('; ');
 return r.json();
}
async function native(route,side,body){
 const r=await fetch(origins[side]+'/api'+route,{method:body?'POST':'GET',headers:{'Content-Type':'application/json','X-Agent-Id':'default'},...(body?{body:JSON.stringify(body)}:{}),signal:AbortSignal.timeout(20000)});
 if(!r.ok)throw new Error('Native '+r.status+' '+route);return r.json();
}
async function run(side){
 const state=report.sides[side]={session:side==='alan'?'alan-'+randomUUID():'child-cancel-'+tag};let pending;
 const stop=async()=>{
  if(side==='alan')return app('/api/agent/runs/'+state.run.id+'/cancel',{id:randomUUID()});
  const chats=await native('/chats',side);const rows=Array.isArray(chats)?chats:chats.items;
  const parent=rows.find(v=>v.session_id===state.session&&v.user_id==='default');
  if(!parent)throw new Error('Missing real parent chat');
  return native('/console/chat/stop?chat_id='+encodeURIComponent(parent.id),side,{});
 };
 try{
  const prepare="from pathlib import Path;import sys,re;p=Path(sys.argv[1]);assert re.fullmatch(r'/runtime/work/workspaces/default/acceptance/child-cancel-[a-f0-9]{8}',str(p));p.mkdir(parents=True,exist_ok=False);(p/'delayed.py').write_text(sys.stdin.read())";
  execFileSync(docker,['exec','-i',containers[side],'python','-c',prepare,root],{input:code,encoding:'utf8',timeout:15000});
  await native('/chats',side);
  if(side==='native'){
   pending=new QwenPawClient(origins.native).turn({session:state.session,user:'default',text:prompt,timeoutMs:160000,onEvent:e=>fs.appendFileSync(path.join(out,'alan-child-cancel-'+tag+'-native.ndjson'),JSON.stringify(e)+'\n'),options:{request_context:{allowed_tools:['spawn_subagent'],skills:[]}}}).then(v=>({result:v}),e=>({error:String(e)}));
  }else{
   const cid=state.session.slice(5);state.conversation=cid;
   await app('/api/agent/conversations',{id:cid,title:'子任务停止验收 '+tag});
   state.run=await app('/api/agent/conversations/'+cid+'/turns',{id:randomUUID(),engine:'qwenpaw',text:prompt});
  }
  save();let before;const until=Date.now()+125000;
  while(Date.now()<until){before=probe(side);if(before.alive)break;await sleep(800);}
  state.before=before;check(side+'_real_child_process_started',before?.alive&&!before.late);
  const chats=await native('/chats',side);const rows=Array.isArray(chats)?chats:chats.items;
  state.children=rows.filter(v=>v.source==='subagent'&&v.parent_session_id===state.session&&v.root_session_id===state.session);
  check(side+'_trusted_direct_child_exists',state.children.length===1);
  state.stop=await stop();state.stoppedAt=Date.now();save();
  const deadline=Date.now()+12000;let after;
  do{await sleep(400);after=probe(side);}while(after.alive&&Date.now()<deadline);
  state.immediate=after;check(side+'_child_process_stopped',!after.alive);
  // Wait past the original command's delay. A stop acknowledgement alone is insufficient.
  const remaining=(before.started.started*1000+38000)-Date.now();if(remaining>0)await sleep(remaining);
  state.final=probe(side);check(side+'_no_late_side_effect',!state.final.late&&!state.final.alive);
  if(side==='alan'){
   state.run=await app('/api/agent/runs/'+state.run.id);check('alan_parent_cancelled',state.run.state==='cancelled');
  }else state.stream=await pending;
 }finally{
  // Also stop our own task when an assertion or deadline fails.
  try{state.cleanupStop=await stop();}catch(e){state.cleanupError=String(e);}
  if(pending)await pending;save();
 }
}
try{
 await app('/api/login',cfg.accounts[0]);
 const results=await Promise.allSettled(['native','alan'].map(run));
 const errors=results.filter(v=>v.status==='rejected').map(v=>v.reason.stack);
 if(errors.length)throw new Error(errors.join('\n'));
 report.status='passed';
}catch(e){report.status='failed';report.error=e.stack;process.exitCode=1;}
save();console.log(JSON.stringify({tag,status:report.status,checks:report.checks,error:report.error}));
