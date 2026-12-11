/** Reuse actual student turns and original PDFs in independent upstream installations. */
import {readFile, writeFile, mkdir} from 'node:fs/promises';
import path from 'node:path';
import {DeepTutorClient, QwenPawClient} from '../upstream-parity/native-clients.mjs';

const [branch, source, output] = process.argv.slice(2);
if(!['reading','hint','debug'].includes(branch)||!source||!output) throw Error('Expected reading|hint|debug, source directory, new output directory');
const origin = branch==='debug' ? process.env.QP_ORIGIN : process.env.DT_ORIGIN;
if(!['localhost','127.0.0.1'].includes(new URL(origin).hostname)) throw Error('Use a loopback native QA instance');
const steps = {reading:['page47','insufficient'],hint:['scratch','stuck','student','transfer'],debug:['bug','diagnose','fix']}[branch];
await mkdir(output,{recursive:true});
const client = branch==='debug'?new QwenPawClient(origin):new DeepTutorClient(origin);
let session=branch==='debug'?'classwork-'+crypto.randomUUID():undefined;
const receipts=[];
for(const [i,label] of steps.entries()) {
  const request=JSON.parse(await readFile(path.join(source,label+'-request.json'),'utf8'));
  const options={language:'zh',reply_language_override:'zh'};
  if(branch==='reading') {
    const name=i===0?'lab-booklet.pdf':'preface.pdf', page=request.source.page;
    const form=new FormData();form.append('file',new Blob([await readFile(path.join(source,name))],{type:'application/pdf'}),name);
    const res=await fetch(origin+'/api/reading/materials',{method:'POST',body:form});if(!res.ok)throw Error('Native PDF upload '+res.status);
    const m=await res.json();Object.assign(options,{reading_material_id:m.material_id,reading_material_revision:m.revision||1,
      reading_viewport:{locator:page},reading_references:[{material_id:m.material_id,revision:m.revision||1,locators:[page]}]});
    session=undefined; // The Alan runs used separate conversations for the withheld source.
  }
  const events=[];
  const result=await client.turn({session,user:'synthetic-study-peer',text:request.text,capability:request.capability,options,
    onEvent:e=>events.push(e)});
  session=result.session;
  await writeFile(path.join(output,label+'.json'),JSON.stringify({request:request.text,options,result,events}));
  receipts.push({label,session,length:result.answer.length});
  await writeFile(path.join(output,'result.json'),JSON.stringify({branch,receipts,semanticReview:'pending'},null,2));
}
console.log(JSON.stringify(receipts));
