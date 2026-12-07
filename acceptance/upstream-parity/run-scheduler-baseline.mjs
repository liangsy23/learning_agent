/** J05 native scheduler: reschedule, process restart, real execution and cancel. */
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {execFileSync} from 'node:child_process';
import {randomUUID} from 'node:crypto';

const host=process.env.PARITY_SSH_HOST, container=process.env.PARITY_NATIVE_CONTAINER;
if(!host || !container || ![host,container].every(v=>/^[a-zA-Z0-9_.-]+$/.test(v)) ||
   !container.startsWith('learning-agent-parity-native-'))
  throw new Error('J05 requires the isolated learning-agent-parity-native container, never production');
const origin=process.env.QP_ORIGIN || 'http://127.0.0.1:18388';
const ssh=process.env.PARITY_SSH || 'C:/Windows/System32/OpenSSH/ssh.exe';
const here=path.dirname(fileURLToPath(import.meta.url));
const out=path.resolve(process.env.PARITY_OUT || path.join(here,'../../.local/upstream-parity'));
fs.mkdirSync(out,{recursive:true});
const id='J05-'+randomUUID(), target='/runtime/work/workspaces/default/acceptance/'+id+'.txt';
const cancelledTarget=target+'.cancelled', expected='ALAN-SCHEDULER-'+id;
const report={case:'J05',runId:id,scope:'原生定时任务改期、隔离容器重启、真实模型写入、取消后不执行',startedAt:new Date().toISOString(),checks:[],transportRetries:[],status:'running'};
const file=path.join(out,id+'.json'), ownedJobs=new Set();
const save=()=>fs.writeFileSync(file,JSON.stringify(report,null,2));
const remote=command=>execFileSync(ssh,[host,command],{timeout:45000,maxBuffer:1024*1024}).toString('utf8');
const read=target=>remote(`docker exec ${container} sh -c 'if test -f ${target}; then cat ${target}; fi'`);
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function api(method,route,body) {
  let r;
  for(let attempt=0;attempt<4;attempt++){
    try{
      r=await fetch(origin+route,{method,headers:{'Content-Type':'application/json','X-Agent-Id':'default'},
        ...(body?{body:JSON.stringify(body)}:{}),signal:AbortSignal.timeout(10000)});
      break;
    }catch(error){
      // Reading state after the intentional restart may hit a stale HTTP
      // connection. Never blindly retry a possibly committed mutation.
      if(method!=='GET' || attempt===3)throw error;
      report.transportRetries.push({route,attempt:attempt+1,code:error.cause?.code || error.name,at:new Date().toISOString()});save();
      await delay(500);
    }
  }
  if(!r.ok)throw new Error(`Native scheduler ${method} ${route}: HTTP ${r.status}`);
  return r.json();
}
async function ready() {
  for(let i=0;i<70;i++){
    try{await api('GET','/api/version');return}catch{}
    await delay(500);
  }
  throw new Error('Isolated native QwenPaw did not recover after restart');
}
function check(name,passed,details={}) {
  report.checks.push({name,passed,at:new Date().toISOString(),...details});save();
  console.log(JSON.stringify({case:'J05',name,passed}));
  if(!passed)throw new Error(name);
}
function spec(at,output) {
  return {name:'阿蓝验收 '+id,schedule:{type:'once',run_at:at.toISOString(),timezone:'UTC'},
    task_type:'agent',request:{input:[{type:'message',role:'user',content:[{type:'text',text:
      `这是隔离软件验收。不要联网、不要委派、不要首次使用引导。请实际用文件工具创建 ${output}，全文只能是 ${expected} 加一个换行。只写这个新文件，不访问其他文件；完成后简短确认。`}]}]},
    dispatch:{type:'channel',channel:'console',target:{user_id:'default',session_id:id},silent:true},
    runtime:{max_concurrency:1,timeout_seconds:60,misfire_grace_seconds:120,tool_safety:false},save_result_to_inbox:true};
}
try {
  report.model=await api('GET','/api/models/active');
  check('fresh_owned_targets',read(target)==='' && read(cancelledTarget)==='');
  const originalAt=new Date(Date.now()+35000),changedAt=new Date(Date.now()+65000);
  const job=await api('POST','/api/cron/jobs',spec(originalAt,target));ownedJobs.add(job.id);
  const changed=await api('PUT','/api/cron/jobs/'+job.id,spec(changedAt,target));
  check('schedule_changed',new Date(changed.schedule.run_at).getTime()===changedAt.getTime(),{originalAt,changedAt,jobId:job.id});
  // Only this owned, disposable native instance is restarted.
  remote(`docker restart ${container}`);await ready();
  const restored=await api('GET','/api/cron/jobs/'+job.id);
  check('job_survived_restart',restored.spec.id===job.id && new Date(restored.spec.schedule.run_at).getTime()===changedAt.getTime());
  await delay(Math.max(0,originalAt.getTime()+1500-Date.now()));
  check('old_due_time_did_not_execute',read(target)==='' && (await api('GET','/api/cron/jobs/'+job.id+'/history')).length===0);
  let history=[],actual='';
  for(let i=0;i<120;i++) {
    history=await api('GET','/api/cron/jobs/'+job.id+'/history');
    if(history.some(h=>['success','error','cancelled'].includes(h.status))){actual=read(target);break}
    await delay(500);
  }
  check('one_real_scheduled_execution',history.length===1 && history[0].trigger==='scheduled' && history[0].status==='success',{history});
  check('actual_file_matches',actual===expected+'\n',{file:target,actual});
  const cancelAt=new Date(Date.now()+20000);
  const cancelled=await api('POST','/api/cron/jobs',spec(cancelAt,cancelledTarget));ownedJobs.add(cancelled.id);
  const deletion=await api('DELETE','/api/cron/jobs/'+cancelled.id);ownedJobs.delete(cancelled.id);
  check('cancelled_job_removed',deletion.deleted===true && !(await api('GET','/api/cron/jobs')).some(j=>j.id===cancelled.id));
  await delay(Math.max(0,cancelAt.getTime()+1500-Date.now()));
  check('cancelled_due_time_no_side_effect',read(cancelledTarget)==='',{file:cancelledTarget});
  report.status='execution-passed-review-pending';report.semanticReview='pending';report.frontendReview='pending';
}catch(error){report.status='failed';report.error=error.message;process.exitCode=1;console.error(error.message)}
finally {
  report.cleanup=[];
  // A lost create response can leave a committed job whose id was not read.
  // Reconcile by this run's exact unique name before cleanup, without resubmitting.
  try {
    for(const job of await api('GET','/api/cron/jobs'))if(job.name==='阿蓝验收 '+id)ownedJobs.add(job.id);
  }catch(error){report.cleanup.push({reconcile:false,error:error.message});process.exitCode=1}
  for(const job of ownedJobs) {
    try{await api('DELETE','/api/cron/jobs/'+job);report.cleanup.push({job,deleted:true})}
    catch(error){report.cleanup.push({job,deleted:false,error:error.message});process.exitCode=1}
  }
  report.finishedAt=new Date().toISOString();save();
}
