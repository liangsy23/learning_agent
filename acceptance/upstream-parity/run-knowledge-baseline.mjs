/** Native DeepTutor retrieval, using the same independently indexed fixture. */
import fs from 'node:fs/promises';
import path from 'node:path';
import assert from 'node:assert/strict';
import {DeepTutorClient} from './native-clients.mjs';
const origin=process.env.DEEPTUTOR_ORIGIN||'http://127.0.0.1:18891';
assert(['localhost','127.0.0.1'].includes(new URL(origin).hostname));
const knowledge=process.env.DT_KNOWLEDGE_ID;
assert(knowledge,'DT_KNOWLEDGE_ID must be the actual ready native collection ID');
const output=process.env.PARITY_OUT||'.local/upstream-parity';await fs.mkdir(output,{recursive:true});
const report={case:'J01-native-indexed-retrieval',knowledge,turns:[],checks:[],semanticReview:'pending',frontendReview:'pending'};
const events=[],client=new DeepTutorClient(origin);
const check=(name,ok)=>{report.checks.push({name,passed:!!ok});assert(ok,name);};
try{
 for(const text of ['请从当前选定的实验资料中核对：最终使用的增益、输入4 V时的实际输出、验收标签、下一次校准地点；还需要下一次校准日期和供电电流。资料没有写明的请直说缺少，不要推断。','接着刚才的材料，输入改为2 V时实际输出多少？同时再说一下验收标签，不要改文件或建任务。']){
  const result=await client.turn({session:report.session,text,capability:'chat',options:{knowledge_bases:[knowledge],language:'zh',reply_language_override:'zh'},timeoutMs:180000,onEvent:e=>events.push(e)});
  report.session=result.session;report.turns.push({text,result});
 }
 const [first,second]=report.turns.map(t=>t.result.answer);
 check('actual_native_turns_completed',report.turns.every(t=>t.result.completed));
 check('final_conditions_read',first.includes('1.8')&&first.includes('6.8')&&first.includes('R-17'));
 check('unseen_fixture_label_read',first.includes(process.env.PARITY_FIXTURE_TOKEN||'7429'));
 check('missing_facts_stated',/未提供|缺少|未给|没有|未明确|未记/.test(first));
 check('continuation_uses_final_gain',second.includes('3.6'));
 report.status='execution-passed-review-pending';
}catch(e){report.status='failed';report.error=e.message;process.exitCode=1;}
finally{
 await fs.writeFile(path.join(output,'native-knowledge-retrieval.json'),JSON.stringify(report,null,2));
 await fs.writeFile(path.join(output,'native-knowledge-retrieval.ndjson'),events.map(e=>JSON.stringify(e)).join('\n'));
 console.log(JSON.stringify({case:report.case,status:report.status,session:report.session,checks:report.checks,error:report.error}));
}
