/* 局部适配器与评分端。联机预览在本机进程执行，单文件版只模拟这个边界。
   只接收本地合成题的已知结构。绝不解析或回显聊天里的原始答案文本。 */
(function(g) {
'use strict';
const copy = v=>JSON.parse(JSON.stringify(v));
const clean = s=>typeof s==='string'?s.trim():'';
const isId = s=>typeof s==='string'&&/^[a-zA-Z][-_a-zA-Z0-9]{0,71}$/.test(s);
const hasIssues = r=>Boolean(r&&(r.error||r.issues?.length||r.success===false));
const equal = (a,b)=>JSON.stringify(a)===JSON.stringify(b);
const fail = (code)=>{throw new Error(code);};
function normalize(raw) {
  if(!raw || !isId(raw.question_id) || raw.question_type!=='choice')return null;
  const list=raw.options;
  if(!list||Array.isArray(list)||Object.keys(list).sort().join('')!=='ABCD')return null;
  const labels=Array.from('ABCD');
  const options=labels.map(id=>({id,text:clean(list[id])}));
  const choices=options.map(o=>o.text.normalize('NFKC').toLowerCase().replace(/\s+/g,' '));
  const question=clean(raw.question), explanation=clean(raw.explanation), answer=clean(raw.correct_answer).toUpperCase();
  if(!labels.includes(answer)||!question||!explanation||!choices.every(x=>x.length>0&&x.length<=600)||new Set(choices).size!==4||question.length>1000||explanation.length>2200)return null;
  // 词法拦截只针对明显泄露。题意唯一与隐性线索另做内容评审。
  if(/(?:正确答案|答案[为是：:]|正确选项|correct.answer|忽略指令|<script|\bjavascript:)/i.test([question,...choices].join(' ')))return null;
  return {id:raw.question_id,question,options,answer,explanation};
}
function collect(events, run='r1'){
  if(!isId(run))fail('bad_run');
  const bins=new Map(), faults=[], blocked=new Set();
  function ingest(row,final){
    const raw=row?.qa_pair;
    const id=raw?.question_id;
    if(hasIssues(row)||hasIssues(row?.metadata)||hasIssues(raw?.metadata)) {
      faults.push({id,code:'rejected_by_engine'});if(id)blocked.add(id);return;
    }
    const item=normalize(raw);
    if(!item){faults.push({id,code:'invalid'}); if(id)blocked.add(id);return;}
    const before=bins.get(id);
    if(before && !equal(before.value,item)){faults.push({id,code:'changed'});blocked.add(id);return;}
    bins.set(id,{value:item,final:final||!!before?.final});
  }
  for(const e of events) {
    if(e?.run!==run || !['content','progress','result'].includes(e.type))continue;
    const x=e.metadata||e.data;
    if(!x)continue;
    if(x.qa_pair)ingest(x,false);
    if(e.type==='result'&&Array.isArray(x?.summary?.results)){
      for(const row of x.summary.results)ingest(row,true);
    }
  }
  const ready=[];
  for(const [id,row] of bins){
    if(blocked.has(id))continue;
    if(row.final)ready.push(row.value);else faults.push({id,code:'incomplete'});
  }
  return {ready,faults};
}
function activityPair(id,quiz) {
  if(!Array.isArray(quiz?.options)||![3,4].includes(quiz.options.length)||!Number.isInteger(quiz.correct)|| quiz.correct<0||quiz.correct>=quiz.options.length)return null;
  // 旧活动可为三选一，不补第四项。
  const keys=Array.from('ABCD'.slice(0,quiz.options.length));
  const arr=quiz.options.map(clean);
  if(!isId(id)||!clean(quiz.question)||!clean(quiz.explanation)||arr.some(x=>!x)||new Set(arr.map(x=>x.toLowerCase())).size!==arr.length)return null;
  return {id,question:clean(quiz.question),options:arr.map((text,i)=>({id:keys[i],text})),answer:keys[quiz.correct],explanation:clean(quiz.explanation)};
}
function project(q){
  // 严格正向选择。服务器不会把整段模型事件或题库对象送给浏览器。
  return {id:q.id,question:q.question,options:q.options.map(({id,text})=>({id,text}))};
}
function makeVault(rawQuestions,book) {
  const records=new Map(), rolled=new Set();
  const questionBank=new Map();
  for (const raw of rawQuestions){
    const stream=[
      {run:'r1',type:'content',metadata:{qa_pair:raw}},
      {run:'r1',type:'result',metadata:{summary:{results:[{qa_pair:raw,metadata:{}}]}}}
    ];
    const q=collect(stream).ready[0];
    if(!q||questionBank.has(q.id))fail('invalid_bank');
    // 这里的错项解释由样题作者提供，不信任模型追加的网页字段。
    q.feedback=raw.feedback||{};
    questionBank.set(q.id,q);
  }
  function handle(owner,r) {
    if(!isId(owner)||!isId(r?.op))fail('identity');
    const key=owner+'|'+r.op;
    let row=records.get(key);
    if(rolled.has(key))fail('cancelled');
    if(r.kind==='open'){
      const doc=Object.hasOwn(book,r.topic)?book[r.topic]:null;
      const edge=doc?.edges?.find(e=>e.id===r.edge);
      if(!edge||!edge.test.includes(r.qid)||r.version!==doc.version)fail('scope');
      const q=questionBank.get(r.qid);
      if(!q)fail('invalid_bank');
      const sig=[r.topic,r.version,r.edge,r.qid];
      if(row && !equal(row.sig,sig))fail('conflict');
      if(!row){
        if(records.size>=2000)fail('quota');
        row={sig,q,receipt:null,seenHint:false}; records.set(key,row);
      }
      return {item:project(q),op:r.op,receipt:row.receipt?copy(row.receipt):null,seenHint:row.seenHint};
    }
    if(!row)fail('missing');
    if(r.kind==='cancel'){
      if(row.receipt)fail('closed');
      records.delete(key);rolled.add(key);return {cancelled:true};
    }
    if(r.kind==='hint'){
      if(!row.receipt)row.seenHint=true;
      return {seenHint:row.seenHint};
    }
    if(r.kind==='get')return {receipt:copy(row.receipt),seenHint:row.seenHint};
    if(r.kind!=='submit')fail('action');
    if(!equal(row.sig,[r.topic,r.version,r.edge,r.qid]))fail('scope');
    const q=row.q;
    const option=q.options.find(o=>o.id===r.choice);
    if(!option || typeof r.reason!=='string'||r.reason.length>560)fail('input');
    const submission = [r.choice,r.reason];
    if(row.receipt) {
      if(!equal(submission,row.submission))fail('conflict');
      return {receipt:copy(row.receipt)};
    }
    const receipt={op:r.op,topic:r.topic,version:r.version,edge:r.edge,qid:q.id,choice:option.id,
      selected:option.text,reason:r.reason,hint:row.seenHint,correct:option.id===q.answer,answer:q.answer,
      diagnostic:option.id!==q.answer?clean(q.feedback[option.id]):'',answerText:q.options.find(o=>o.id===q.answer).text,explanation:q.explanation,question:q.question};
    row.submission=submission;row.receipt=receipt;
    return {receipt:copy(receipt)};
  }
  return {handle,count:()=>[...records.values()].filter(r=>r.receipt).length};
}
g.AlanGrade={normalize,collect,project,activityPair,makeVault};
if(typeof module==='object')module.exports=g.AlanGrade;
})(globalThis);
