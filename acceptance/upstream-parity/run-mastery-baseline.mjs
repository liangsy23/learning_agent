/** Real native learning turns. Model verdicts are saved for semantic review. */
import fs from 'node:fs/promises';
import path from 'node:path';
import assert from 'node:assert/strict';
import {DeepTutorClient} from './native-clients.mjs';
const origin=process.env.DEEPTUTOR_ORIGIN||'http://127.0.0.1:18891';
if(!['127.0.0.1','localhost'].includes(new URL(origin).hostname))throw new Error('Use an isolated loopback native runtime');
const directory=path.resolve(process.env.PARITY_OUTPUT||'.local/upstream-parity');await fs.mkdir(directory,{recursive:true});
const report={case:'J02-native-mastery-short',started:new Date().toISOString(),origin,turns:[],checks:[],semanticReview:'pending',frontendReview:'pending'};
let allEvents=[];
const check=(name,passed)=>{report.checks.push({name,passed:!!passed});assert(passed,name);};
const client=new DeepTutorClient(origin);
async function turn(text,options={}){
 const events=[];const start=Date.now();
 try{
  const result=await client.turn({session:report.session,text,capability:'mastery_path',timeoutMs:300000,
   options:{language:'zh',reply_language_override:'zh',...options},onEvent:e=>{events.push(e);allEvents.push(e);},
   onWait:()=>({text:'这是独立诊断模拟：我还不确定自己掌握到哪一步，只学τ=RC的计算。请直接开始一道简答诊断题，暂时不安排提醒和其他专题。'})});
  report.session=result.session;report.turns.push({text,result,elapsedMs:Date.now()-start});return result;
 }finally{await fs.writeFile(path.join(directory,'native-mastery-short-events.ndjson'),allEvents.map(e=>JSON.stringify(e)).join('\n'));}
}
try{
 let result=await turn('这是独立的软件验收模拟。我想学懂一阶RC电路的时间常数，只围绕τ=RC一个知识点，不需要完整课程路线。请先实际出一道简答计算诊断题：R=4.7 kΩ，C=100 nF，求τ。不要选择题，等我作答再讲解，不要提前告诉答案，不要假设我已经掌握。');
 const cards=result.products.filter(p=>p.mastery_question).map(p=>p.mastery_question);
 check('native_short_question_created',cards.length>0);const card=cards.at(-1);
 check('native_card_is_short',card.question_type==='short');check('answer_not_exposed',!JSON.stringify(card).includes('expected_answer'));
 const text='我算出4.7 ms，因为我把100 nF换成了1 µF。';
 result=await turn(text,{mastery_answer:{question_id:card.question_id,text}});
 const grades=result.products.filter(p=>p.mastery_grade).map(p=>typeof p.mastery_grade.result==='object'?p.mastery_grade.result:p.mastery_grade);
 report.grades=grades;check('wrong_attempt_actually_graded',grades.some(g=>g.question_id===card.question_id&&g.is_correct===false&&g.final!==false));
 report.status='execution-passed-review-pending';
}catch(error){report.status='failed';report.error=error.message;process.exitCode=1;}
finally{await fs.writeFile(path.join(directory,'native-mastery-short.json'),JSON.stringify(report,null,2));console.log(JSON.stringify({case:report.case,status:report.status,session:report.session,checks:report.checks,error:report.error}));}
