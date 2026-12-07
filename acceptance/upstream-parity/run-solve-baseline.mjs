/** Original DeepTutor solve-mode baseline; records real plan/tool events. */
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {DeepTutorClient} from './native-clients.mjs';
import {nativeToolNames} from './evaluate.mjs';

const origin=process.env.DT_ORIGIN || 'http://127.0.0.1:18801';
const out=path.resolve(process.env.PARITY_OUT || path.join(path.dirname(fileURLToPath(import.meta.url)),'../../.local/upstream-parity'));
fs.mkdirSync(out,{recursive:true});
const runId='J01-S2-'+new Date().toISOString().replace(/[:.]/g,'-'),file=path.join(out,runId+'.json');
const report={runId,case:'J01-S2',scope:'DeepTutor 原生 deep_solve 计划和工具状态、RC 计算与同会话更正；不含资料索引',turns:[],status:'running'};
const client=new DeepTutorClient(origin);let session;
const tasks=[
 {capability:'deep_solve',text:'这是阿蓝验收的独立虚构 RC 电路题。用原生解题模式制定并完成解题步骤，不联网，不访问私人文件，不创建提醒。理想 RC 低通，电容初始电压为 0，输入在 t=0 从 0 跳变至 5 V，R=1 kΩ，C=1 μF。求电容电压表达式、时间常数、t=2 ms 时电压，并核对 t=0 与 t 趋于无穷的边界。给出推导，结果保留至少两位小数。',expected:5*(1-Math.exp(-2))},
 {capability:'chat',text:'更正刚才那道题：电阻应为 2 kΩ，其他条件不变。沿用同一题，重新给出时间常数和 t=2 ms 的电压，说明为什么不能沿用旧数值。不要修改其他文件或创建任务。',expected:5*(1-Math.exp(-1))},
];
try {
 const options=await fetch(origin+'/api/settings/llm-options').then(r=>r.json());
 report.model=options.options?.find(m=>m.is_active_default)?.model;
 for(let i=0;i<tasks.length;i++) {
  const task=tasks[i],events=[],start=Date.now();
  const result=await client.turn({session,...task,onEvent:e=>{events.push(e);fs.appendFileSync(path.join(out,runId+`-turn${i+1}.ndjson`),JSON.stringify(e)+'\n')}});
  session=result.session;
  const numbers=[...result.answer.matchAll(/(?<![\d.])-?\d+(?:\.\d+)?(?![\d.])/g)].map(m=>Number(m[0]));
  const approximationFound=numbers.some(v=>Math.abs(v-task.expected)<0.011);
  report.turns.push({index:i+1,input:task.text,capability:task.capability,...result,elapsedMs:Date.now()-start,
    toolNames:nativeToolNames(events),expectedVoltage:task.expected,approximationFound,semanticReview:'pending',frontendReview:'pending'});
  fs.writeFileSync(file,JSON.stringify(report,null,2));
  console.log(JSON.stringify({case:'J01-S2',turn:i+1,toolNames:nativeToolNames(events),approximationFound,answerPreview:result.answer.slice(0,200)}));
  if(!approximationFound)throw new Error('Expected RC voltage was not found; semantic review required');
 }
 report.status='checks-passed-review-pending';
}catch(error){report.status='failed';report.error=error.message;process.exitCode=1;console.error(error.message)}
fs.writeFileSync(file,JSON.stringify(report,null,2));
