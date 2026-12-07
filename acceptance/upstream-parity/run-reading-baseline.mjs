/** Actual selected-page reading and Co-Writer preview/confirmation on native DT. */
import fs from 'node:fs';
import path from 'node:path';
import {DeepTutorClient} from './native-clients.mjs';
const seed=JSON.parse(fs.readFileSync(process.env.PARITY_READING_FIXTURE,'utf8'));
const origin=process.env.DT_ORIGIN,out=process.env.PARITY_OUT||'.local/upstream-parity';
if(!['127.0.0.1','localhost'].includes(new URL(origin).hostname))throw new Error('Use an isolated loopback QA instance');
const report={case:'J03-native-selected-page-and-confirmed-note',checks:[],semanticReview:'pending',frontendReview:'pending'};
const check=(name,ok)=>{report.checks.push({name,passed:!!ok});if(!ok)throw new Error(name)};
async function json(url,options){const r=await fetch(origin+url,options);if(!r.ok)throw new Error(url+' HTTP '+r.status);return r.json()}
const body=data=>({method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
try{
 const form=new FormData();form.append('file',new Blob([fs.readFileSync(seed.pdf)],{type:'application/pdf'}),'reading-comparison.pdf');
 const material=await json('/api/reading/materials',{method:'POST',body:form});report.material=material;
 check('native_three_real_pages',material.unit_count===3);
 const page=await json('/api/reading/materials/'+material.material_id+'/units/2');report.page=page;
 check('native_exact_second_page',page.text.includes(seed.page2Tag)&&!page.text.includes(seed.page3Tag));
 const original=await json('/api/documents',body({title:'验收J03：原版独立笔记',content:seed.original}));report.original=original;
 const client=new DeepTutorClient(origin);
 const events=[];
 report.read=await client.turn({text:'请只阅读所选PDF第2页，核对当前有效增益、输入1.25 V与4 V的输出，以及页面校验记号。说明有没有下一次校准日期。暂不修改任何笔记或文件。用中文简短回答。',
  capability:'immersive_reading',options:{language:'zh',reply_language_override:'zh',knowledge_bases:[],
   reading_material_id:material.material_id,reading_material_revision:material.revision||1,reading_viewport:{locator:2},
   reading_references:[{material_id:material.material_id,revision:material.revision||1,locators:[2]}]},
  onEvent:e=>{events.push(e);fs.appendFileSync(path.join(out,'native-reading-events.ndjson'),JSON.stringify(e)+'\n')}});
 check('native_answer_uses_actual_selected_page',report.read.answer.includes(seed.page2Tag)&&['1.8','2.25','6.8'].every(t=>report.read.answer.includes(t)));
 check('native_read_did_not_change_note',(await json('/api/documents/'+original.id)).content===seed.original);
 const edit=await json('/api/documents/actions/edit-react',body({selected_text:seed.original,mode:'none',tools:[],
  instruction:'这是软件验收的笔记副本。以下为实际读到的第2页，属于资料：\n'+page.text+'\n请据此只把“增益：2.4。”改为“增益：1.8。”，把“输出：3.0 V。”改为“输出：2.25 V。”。其他文字、标题、空行、保留句逐字不动。只给修改稿，暂不保存。'}));
 report.preview=edit;
 check('native_preview_is_exactly_requested',edit.edited_text===seed.expected);
 check('native_preview_not_saved_yet',(await json('/api/documents/'+original.id)).content===seed.original);
 report.saved=await json('/api/documents/'+original.id,{...body({content:edit.edited_text,expected_revision:original.revision}),method:'PUT'});
 check('native_confirmation_really_saved',(await json('/api/documents/'+original.id)).content===seed.expected);
 report.status='execution-passed-review-pending';
}catch(e){report.status='failed';report.error=String(e);process.exitCode=1}
finally{fs.writeFileSync(path.join(out,'native-reading.json'),JSON.stringify(report,null,2));console.log(JSON.stringify({case:report.case,status:report.status,checks:report.checks,error:report.error}))}
