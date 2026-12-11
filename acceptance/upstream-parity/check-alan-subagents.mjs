// Exercise QwenPaw's product-native workers, not Codex development agents.
import fs from 'node:fs';
import path from 'node:path';
import {execFileSync} from 'node:child_process';
import {randomUUID,createHash} from 'node:crypto';
import {QwenPawClient} from './native-clients.mjs';

const out=path.resolve(process.env.PARITY_OUT||'.local/upstream-parity');
const cfg=JSON.parse(fs.readFileSync(process.env.ALAN_PARITY_CREDENTIALS,'utf8'));
const nativeOrigin=process.env.QP_NATIVE_ORIGIN||'http://127.0.0.1:18888';
const appOrigin=process.env.QP_APP_ORIGIN||'http://127.0.0.1:18889';
const docker=process.env.PARITY_DOCKER;
if(!docker||!fs.existsSync(docker))throw new Error('Set existing PARITY_DOCKER');
for(const origin of [cfg.origin,nativeOrigin,appOrigin])if(!['localhost','127.0.0.1'].includes(new URL(origin).hostname))throw new Error('Isolated loopback QA only');
const tag=randomUUID().slice(0,8),root='/runtime/work/workspaces/default/acceptance/subagents-'+tag;
const scenario=process.env.PARITY_SUBAGENT_FIXTURE?JSON.parse(fs.readFileSync(process.env.PARITY_SUBAGENT_FIXTURE,'utf8')):null;
const expand=text=>text.replaceAll('{ROOT}',root).replaceAll('{TAG}',tag);
const files=scenario?Object.fromEntries(Object.entries(scenario.files).map(([name,body])=>[name,expand(body)])):{
 'setup.md':`# 云脊实验 ${tag}\n\n只用于软件验收。\n旧增益1.8已作废，当前有效电压增益为1.6。\n输出上限6.5 V；实际输出=min(增益×输入,上限)。\nR=4.7 kΩ；C=100 nF。\n校准日期、供电电流没有记录。\n保留句：蓝色书签停在第七行。\n`,
 'ledger.md':'# 待核对记录\n\n学生原记录：100 nF = 1 µF，所以时间常数为4.7 ms。\n待计算输入电压：0.5 V、1.25 V、4.2 V。\n请按setup.md的有效参数分别计算线性输出和实际限幅输出。\n',
};
const report={case:scenario?.name||'native-parallel-review',tag,root,checks:[],sides:{},status:'running',semanticReview:'pending',frontendReview:'pending'};
const save=()=>fs.writeFileSync(path.join(out,'alan-subagents-'+tag+'.json'),JSON.stringify(report,null,2));
const check=(name,value)=>{report.checks.push({name,passed:!!value});save();if(!value)throw new Error(name);};
const hash=s=>createHash('sha256').update(s).digest('hex');
const containers={native:'alan-parity-native-qwenpaw',alan:'alan-parity-app-qwenpaw-1'};
function fixture(side,write){
 const code="import json,sys,re,hashlib\nfrom pathlib import Path\np=json.load(sys.stdin);r=Path(p['root']).resolve()\nassert re.fullmatch(r'/runtime/work/workspaces/default/acceptance/subagents-[a-f0-9]{8}',str(r))\nif p['write']:r.mkdir(parents=True,exist_ok=False)\nresult={}\nfor name,body in p['files'].items():\n assert re.fullmatch(r'[a-z]+[.]md',name)\n f=r/name\n if p['write']:\n  with f.open('x',encoding='utf8')as h:h.write(body)\n result[name]=hashlib.sha256(f.read_bytes()).hexdigest()\nprint(json.dumps(result))";
 return JSON.parse(execFileSync(docker,['exec','-i',containers[side],'python','-c',code],{input:JSON.stringify({root,files,write}),encoding:'utf8',timeout:30000}));
}
const prompt=scenario?expand(scenario.prompt):`这是独立的软件验收，无需初始引导。请实际并行委派两名子Agent读取同一份实验资料，再由你汇总。使用原生批量委派，两名都只允许read_file，skills为空，不联网、不改文件、不创建定时任务、不再次委派。\n第一名读取 ${root}/setup.md 和 ${root}/ledger.md，核查记录中的单位换算与时间常数，返回正确值、当前增益、资料编号、保留句，以及哪些信息没有记录。\n第二名读取同样两份文件，按最新有效增益独立计算三个输入的线性输出与实际限幅输出，返回计算与资料编号。\n等待两名真实完成后再合并成简短核对结果。先别保存，只汇总；每名的完整任务中都明确包含上述文件路径和要求，它们没有你的对话上下文。`;
report.prompt=prompt;
const record=(side,e)=>fs.appendFileSync(path.join(out,'alan-subagents-'+tag+'-'+side+'.ndjson'),JSON.stringify(e)+'\n');
let cookie='';
async function app(route,body){
 const r=await fetch(cfg.origin+route,{method:body?'POST':'GET',headers:{'Content-Type':'application/json','X-Learning-Client':'1',...(cookie?{Cookie:cookie}:{})},...(body?{body:JSON.stringify(body)}:{}),signal:AbortSignal.timeout(30000)});
 if(!r.ok)throw new Error('App '+r.status+' '+route);
 if(route==='/api/login')cookie=r.headers.getSetCookie().map(s=>s.split(';')[0]).join('; ');
 return r.json();
}
async function native(){
 const events=[];
 const result=await new QwenPawClient(nativeOrigin).turn({session:'subagents-'+tag,user:'default',text:prompt,timeoutMs:360000,onEvent:e=>{events.push(e);record('native',e);},options:{request_context:{subagent_skills:[]}}});
 report.sides.native={...report.sides.native,...result};
 return events;
}
async function alan(){
 await app('/api/login',cfg.accounts[0]);const cid=randomUUID();
 await app('/api/agent/conversations',{id:cid,title:'并行核查实验 '+tag});report.sides.alan={...report.sides.alan,conversation:cid};save();
 let run=await app('/api/agent/conversations/'+cid+'/turns',{id:randomUUID(),engine:'qwenpaw',text:prompt});
 const deadline=Date.now()+360000;
 while(Date.now()<deadline){
  run=await app('/api/agent/runs/'+run.id);
  if(['completed','failed','cancelled','interrupted','waiting_input'].includes(run.state))break;
  await new Promise(r=>setTimeout(r,600));
 }
 report.sides.alan.run=run;
 check('app_parent_completed',run.state==='completed');
 const detail=await app('/api/agent/conversations/'+cid);
 const message=detail.messages.findLast(m=>m.role==='assistant'&&m.run_id===run.id);
 report.sides.alan.message=message;
 const response=await fetch(cfg.origin+'/api/agent/runs/'+run.id+'/events?follow=false',{headers:{Cookie:cookie}});
 if(!response.ok)throw new Error('Cannot read app events');
 const rows=(await response.text()).split('\n').filter(Boolean).map(JSON.parse);
 for(const event of rows)record('alan',event);
 check('parent_did_not_save_files',!message.data.files?.length);
 return rows;
}
try{
 for(const side of ['native','alan'])report.sides[side]={before:fixture(side,true)};
 save();
 const results=await Promise.allSettled([native(),alan()]);
 const errors=results.filter(r=>r.status==='rejected').map(r=>r.reason.stack);
 for(const side of ['native','alan']){
  report.sides[side].after=fixture(side,false);
  check(side+'_source_bytes_unchanged',Object.entries(files).every(([name,body])=>report.sides[side].after[name]===hash(body)));
 }
 if(errors.length)throw new Error(errors.join('\n'));
 // Child completion, actual reads, parent/root provenance, content and pixels
 // need independent review of the native chats; no text-only delegation claim.
 report.status='parent-completed-child-review-pending';
}catch(e){report.status='failed';report.error=e.stack;process.exitCode=1;}
save();console.log(JSON.stringify({tag,status:report.status,checks:report.checks,error:report.error}));
