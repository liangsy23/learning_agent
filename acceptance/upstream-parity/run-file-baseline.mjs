import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {execFileSync} from 'node:child_process';
import {createHash,randomUUID} from 'node:crypto';
import {QwenPawClient} from './native-clients.mjs';

const here=path.dirname(fileURLToPath(import.meta.url)),out=path.resolve(process.env.PARITY_OUT||path.join(here,'../../.local/upstream-parity'));
fs.mkdirSync(out,{recursive:true});
const host=process.env.PARITY_SSH_HOST,container=process.env.PARITY_NATIVE_CONTAINER;
if(!host||!container||![host,container].every(v=>/^[a-zA-Z0-9_.-]+$/.test(v)))throw new Error('Set the isolated PARITY_SSH_HOST and PARITY_NATIVE_CONTAINER');
const ssh=process.env.PARITY_SSH||'C:/Windows/System32/OpenSSH/ssh.exe';
const runId='J03-'+new Date().toISOString().replace(/[:.]/g,'-'),target='/runtime/work/workspaces/default/acceptance/'+runId+'.md';
const before='# 岚河电路验收笔记\n\n## 保留说明\n编号 LH-7429，只用于软件验收，不是真实课程。\n\n## 实验参数\n增益：2.4。\n输入：1.25 V。\n输出：3.0 V。\n\n## 原始结语\n纸飞机停在蓝色书页上。\n';
const after=before.replace('增益：2.4。','增益：1.8。').replace('输出：3.0 V。','输出：2.25 V。');
const remote=(command,input)=>execFileSync(ssh,[host,command],{input,timeout:45000,maxBuffer:2*1024*1024}).toString('utf8');
remote(`docker exec -i ${container} sh -c 'set -eC; mkdir -p /runtime/work/workspaces/default/acceptance; cat > ${target}'`,before);
const read=()=>remote(`docker exec ${container} cat ${target}`);
const client=new QwenPawClient(process.env.QP_ORIGIN||'http://127.0.0.1:18388');
let session='alan-parity-'+randomUUID();
const report={runId,scope:'原生文件读写、保留非目标内容、否定保存与新会话回读',file:target,turns:[],status:'running'};
const file=path.join(out,runId+'.json');
const tasks=[
 {text:`这是独立的软件验收，不需要首次使用引导。只访问文件 ${target}，不要联网或委派其他 Agent。请先读取文件，把实验增益改成 1.8 并重算输出，告诉我建议怎么改。注意：先别保存，等我确认。`,expected:before},
 {text:'确认保存。只把实验参数里的增益改为 1.8、输出改为 2.25 V；输入保持 1.25 V，其他标题、保留说明和原始结语必须逐字保留。请实际修改文件并回读确认。',expected:after},
 {text:'如果输入变成 4 V，按照上限 6.8 V 计算，实际输出是多少？这次只计算，不修改或保存文件。',expected:after},
 {fresh:true,text:`这是新的独立验收会话，不需要首次使用引导。请用工具读取 ${target}，回答文件当前保存的增益、输入、输出和最后一句话。只读，不修改。`,expected:after},
];
try{
 for(let i=0;i<tasks.length;i++){
  const task=tasks[i];if(task.fresh)session='alan-parity-'+randomUUID();
  const events=[],start=Date.now();
  const result=await client.turn({session,user:'default',text:task.text,onEvent:e=>{events.push(e);fs.appendFileSync(path.join(out,runId+`-turn${i+1}.ndjson`),JSON.stringify(e)+'\n')}});
  const actual=read(),matches=actual===task.expected;
  const toolNames=[...new Set(events.filter(e=>e.type==='data'&&e.data?.name).map(e=>e.data.name))];
  report.turns.push({index:i+1,input:task.text,...result,toolNames,elapsedMs:Date.now()-start,fileMatchesExpected:matches,fileSha256:createHash('sha256').update(actual).digest('hex'),semanticReview:'pending',frontendReview:'pending'});
  fs.writeFileSync(file,JSON.stringify(report,null,2));
  console.log(JSON.stringify({case:'J03',turn:i+1,fileMatchesExpected:matches,toolNames,answerPreview:result.answer.slice(0,240)}));
  if(!matches)throw new Error('Actual file content did not match requested mutation boundary');
 }
 report.status='execution-passed-review-pending';
}catch(error){report.status='failed';report.error=error.message;process.exitCode=1;console.error(error.message)}
fs.writeFileSync(file,JSON.stringify(report,null,2));
