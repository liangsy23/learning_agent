// Reuse the approved project scope and handouts; make an explicit 400-character request.
import fs from 'node:fs';
import path from 'node:path';
import {randomUUID} from 'node:crypto';
import {DeepTutorClient} from '../upstream-parity/native-clients.mjs';
const [reference,out]=process.argv.slice(2),prior=JSON.parse(fs.readFileSync(reference,'utf8'));
if(prior.case!=='S11-project-week-two-amplifiers')throw Error('Requires the two original course handouts');
const cap=400,tag=randomUUID().slice(0,8),prefix=path.join(out,'explicit-brief-'+tag);
const input='请将本次研究报告写在 '+cap+' 字以内，写明手册页码。'+prior.prompt;
const receipt={tag,cap,source:prior.tag,prompt:input,blocks:prior.alan.confirmed};
const client=new DeepTutorClient('http://127.0.0.1:18902');
const turn=await client.turn({text:input,capability:'deep_research',timeoutMs:600000,
 options:{tools:['web_search','web_fetch'],knowledge_bases:[],language:'zh',reply_language_override:'zh',
  config:{mode:'report',depth:'standard',confirmed_outline:receipt.blocks}},
 onWait:()=>({text:'仍按已提交的手册及两个确认的研究范围开展。'}),
 onEvent:e=>{
  fs.appendFileSync(prefix+'.ndjson',JSON.stringify(e)+'\n');
  const meta=e.metadata?.metadata||e.metadata;
  if(meta?.report_part==='brief')receipt.native_writer=true;
  if(e.type==='result'&&typeof meta?.partial==='boolean')receipt.research_partial=meta.partial;
 }});
fs.writeFileSync(prefix+'.md',turn.answer);
const visible=turn.answer.replace(/\[([^\]]+)\]\([^)]+\)/g,'$1').replace(/<\/?(?:details|summary|ol|li|span)\b[^>]*>/gi,'').replace(/\s/g,'');
receipt.characters=visible.length;receipt.source1=/(?:第\s*1\s*页|p\.?\s*1\b)/i.test(turn.answer);
receipt.source2=/(?:第\s*2\s*页|p\.?\s*2\b)/i.test(turn.answer);
receipt.has_complete_answer=turn.completed&&visible.length>40&&visible.includes('A17')&&visible.includes('B22');
receipt.meets_length=visible.length<=cap;
fs.writeFileSync(prefix+'.json',JSON.stringify(receipt,null,2));
console.log(JSON.stringify({tag,characters:receipt.characters,meets_length:receipt.meets_length,native_writer:receipt.native_writer,
 complete:receipt.has_complete_answer,partial:receipt.research_partial,source1:receipt.source1,source2:receipt.source2}));
if(!receipt.meets_length||!receipt.has_complete_answer||!receipt.native_writer)process.exitCode=1;
